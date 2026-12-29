"""Set-up commands for Craquant staff: python -m app.cli <command> --help

Runs as the schema owner (MIGRATION_DATABASE_URL), because the app role cannot create tenants,
gates or users. Every change writes an audit event with actor type system. Temporary PINs and
passwords and backup codes are printed once and never stored in clear.
"""

import argparse
import sys
import uuid
from collections.abc import Sequence
from datetime import UTC

from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import IntegrityError

from app.db import resolve_tenant_code
from app.errors import Refusal
from app.models import Host
from app.services import admins, hosts, provisioning
from app.services.guards import SYSTEM
from app.services.tenant_settings import SETTING_NAMES, set_setting
from app.settings import get_settings

ADMIN_COMMANDS = ("list-admins", "reset-admin-password", "reset-admin-totp", "set-admin-active")


class CliError(Exception):
    """A message for the person running the command."""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="VisitorPass set-up")
    commands = parser.add_subparsers(dest="command", required=True)

    tenant = commands.add_parser("create-tenant", help="add a client")
    tenant.add_argument("--code", required=True, help="3 to 20 of a-z, 0-9 and hyphen")
    tenant.add_argument("--name", required=True)

    site = commands.add_parser("create-site", help="add a factory or office")
    site.add_argument("--tenant", required=True, help="tenant code")
    site.add_argument("--name", required=True)

    gate = commands.add_parser("create-gate", help="add a gate to a site")
    gate.add_argument("--tenant", required=True, help="tenant code")
    gate.add_argument("--site", required=True, type=uuid.UUID, help="site ID")
    gate.add_argument("--name", required=True)

    user = commands.add_parser("create-user", help="add a guard or an admin")
    user.add_argument("--tenant", required=True, help="tenant code")
    user.add_argument("--role", required=True, choices=["guard", "admin"])
    user.add_argument("--code", required=True, help="user code: 2 to 20 of a-z, 0-9 and hyphen")
    user.add_argument("--name", required=True)
    user.add_argument("--site", type=uuid.UUID, help="site ID; for a guard only, and required")
    user.add_argument("--mobile", help="required for a guard")

    for name, text in (
        ("reset-pin", "give a guard a new temporary PIN and clear a lockout"),
        ("issue-backup-code", "give a guard a one-time code to use in place of the OTP"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--tenant", required=True, help="tenant code")
        command.add_argument("--user", required=True, help="the guard's user code")

    for name, text in (
        ("reset-admin-password", "give an admin a new temporary password and clear a lock"),
        (
            "reset-admin-totp",
            "remove an admin's authenticator and recovery codes, and give a temporary password",
        ),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--tenant", required=True, help="tenant code")
        command.add_argument("--user", required=True, help="the admin's login")

    active = commands.add_parser("set-admin-active", help="disable or enable an admin")
    active.add_argument("--tenant", required=True, help="tenant code")
    active.add_argument("--user", required=True, help="the admin's login")
    active.add_argument("--active", required=True, choices=["true", "false"])

    admin_list = commands.add_parser("list-admins", help="show a client's admins")
    admin_list.add_argument("--tenant", required=True, help="tenant code")

    setting = commands.add_parser("set-setting", help="change one of a client's settings")
    setting.add_argument("--tenant", required=True, help="tenant code")
    setting.add_argument("--name", required=True, choices=SETTING_NAMES)
    setting.add_argument(
        "--value",
        required=True,
        help="true or false; a list such as +91,+971 for country codes; minutes for the expiry "
        "(5 to 1440); hours for the guard session (1 to 12)",
    )

    host = commands.add_parser("create-host", help="add a person whom visitors come to see")
    host.add_argument("--tenant", required=True, help="tenant code")
    host.add_argument("--name", required=True)
    host.add_argument("--mobile", required=True, help="gets the approval links")
    host.add_argument("--email")
    host.add_argument("--department")
    host.add_argument("--site", type=uuid.UUID, help="site ID; leave out for every site")

    change = commands.add_parser("update-host", help="change, disable or enable a host")
    change.add_argument("--tenant", required=True, help="tenant code")
    change.add_argument("--host", required=True, type=uuid.UUID, help="host ID, see list-hosts")
    change.add_argument("--name")
    change.add_argument("--mobile", help="links already sent stop working")
    change.add_argument("--email", help="empty removes it")
    change.add_argument("--department", help="empty removes it")
    change.add_argument("--active", choices=["true", "false"])
    where = change.add_mutually_exclusive_group()
    where.add_argument("--site", type=uuid.UUID, help="site ID")
    where.add_argument("--all-sites", action="store_true")

    listing = commands.add_parser("list-hosts", help="show a client's hosts")
    listing.add_argument("--tenant", required=True, help="tenant code")
    return parser


def _show(value: int | tuple[str, ...]) -> str:
    return str(value).lower() if isinstance(value, int) else ",".join(value)


def _host_line(host: Host) -> str:
    return "  ".join(
        (
            str(host.id),
            host.name,
            f"mobile ...{host.mobile[-4:]}" if host.mobile else "no mobile",
            host.department or "-",
            f"site {host.site_id}" if host.site_id else "all sites",
            "active" if host.active else "disabled",
        )
    )


def _admin_line(admin: admins.AdminInfo) -> str:
    parts = [
        str(admin.id),
        admin.user_code,
        admin.name,
        "active" if admin.active else "disabled",
        admin.password,
        f"authenticator {'on' if admin.authenticator else 'off'}",
        f"{admin.recovery_codes_left} recovery codes left",
    ]
    if admin.blocked:
        parts.append("blocked after too many wrong codes")
    elif admin.locked_until is not None:
        parts.append(f"locked until {admin.locked_until.astimezone(UTC):%Y-%m-%d %H:%M} UTC")
    return "  ".join(parts)


def _temporary_password_lines(password: str) -> list[str]:
    hours = get_settings().temporary_password_hours
    return [
        f"temporary password (shown once): {password}",
        f"it works for {hours} hours; the admin signs in at /admin and chooses a new one",
    ]


def _run_admin_command(engine: Engine, tenant_id: uuid.UUID, args: argparse.Namespace) -> list[str]:
    if args.command == "list-admins":
        return [_admin_line(a) for a in admins.list_admins(engine, tenant_id)] or ["no admins"]
    unknown = CliError(f"no admin has the login {args.user!r}")
    if args.command == "set-admin-active":
        changed = admins.set_active(engine, tenant_id, args.user, args.active == "true")
        if changed is None:
            raise unknown
        state = "active" if args.active == "true" else "disabled"
        return [f"{args.user} is {'now' if changed else 'already'} {state}"]
    password = admins.reset_password(
        engine, tenant_id, args.user, reset_totp=args.command == "reset-admin-totp"
    )
    if password is None:
        raise unknown
    return _temporary_password_lines(password)


def _tenant_id(engine: Engine, code: str) -> uuid.UUID:
    tenant_id = resolve_tenant_code(code, engine=engine)
    if tenant_id is None:
        raise CliError(f"no active tenant has the code {code!r}")
    return tenant_id


def _run(engine: Engine, args: argparse.Namespace) -> list[str]:
    """Run one command and return the lines to print."""
    if args.command == "create-tenant":
        return [f"tenant ID: {provisioning.create_tenant(engine, code=args.code, name=args.name)}"]

    tenant_id = _tenant_id(engine, args.tenant)
    if args.command == "create-site":
        return [f"site ID: {provisioning.create_site(engine, tenant_id, name=args.name)}"]
    if args.command == "create-gate":
        gate_id = provisioning.create_gate(engine, tenant_id, site_id=args.site, name=args.name)
        return [f"gate ID: {gate_id}"]
    if args.command == "create-user":
        if args.role == "guard" and (args.site is None or args.mobile is None):
            raise CliError("a guard needs --site and --mobile")
        if args.role == "admin" and args.site is not None:
            raise CliError("an admin sees every site; leave out --site")
        user = provisioning.create_user(
            engine,
            tenant_id,
            role=args.role,
            user_code=args.code,
            name=args.name,
            site_id=args.site,
            mobile=args.mobile,
        )
        lines = [f"user ID: {user.id}"]
        if user.temporary_pin is not None:
            lines.append(f"temporary PIN (shown once): {user.temporary_pin}")
        if user.temporary_password is not None:
            lines += _temporary_password_lines(user.temporary_password)
        return lines

    if args.command in ADMIN_COMMANDS:
        return _run_admin_command(engine, tenant_id, args)

    if args.command == "set-setting":
        old, new = set_setting(engine, tenant_id, args.name, args.value)
        return [f"{args.name}: {_show(old)} -> {_show(new)}"]

    if args.command == "create-host":
        host_id = hosts.create_host(
            engine,
            tenant_id,
            name=args.name,
            mobile=args.mobile,
            email=args.email,
            department=args.department,
            site_id=args.site,
        )
        return [f"host ID: {host_id}"]
    if args.command == "update-host":
        changes = hosts.HostChanges(
            name=args.name,
            mobile=args.mobile,
            email=args.email,
            department=args.department,
            active=None if args.active is None else args.active == "true",
            site_id=args.site,
            all_sites=args.all_sites,
        )
        changed = hosts.update_host(engine, tenant_id, args.host, changes)
        if changed is None:
            raise CliError("this client has no host with that ID")
        return [f"changed: {', '.join(changed) or 'nothing'}"]
    if args.command == "list-hosts":
        return [_host_line(h) for h in hosts.all_hosts(engine, tenant_id)] or ["no hosts"]

    user_id = provisioning.find_guard_id(engine, tenant_id, args.user)
    if user_id is None:
        raise CliError(f"no guard has the user code {args.user!r}")
    if args.command == "reset-pin":
        label = "temporary PIN"
        result = provisioning.reset_pin(engine, tenant_id, user_id, SYSTEM)
    else:
        label = "backup code"
        result = provisioning.issue_backup_code(engine, tenant_id, user_id, SYSTEM)
    if isinstance(result, Refusal):
        raise CliError(result.code)
    return [f"{label} (shown once): {result}"]


def main(argv: Sequence[str] | None = None, *, engine: Engine | None = None) -> int:
    args = _parser().parse_args(argv)
    if engine is None:
        url = get_settings().migration_database_url
        if url is None:
            print("error: MIGRATION_DATABASE_URL is not set; see .env.example", file=sys.stderr)
            return 1
        engine = create_engine(url.get_secret_value(), hide_parameters=True)
    try:
        lines = _run(engine, args)
    except (CliError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except IntegrityError as exc:
        # The constraint name says what is wrong without repeating the values.
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        print(f"error: refused by the database rule {constraint}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
