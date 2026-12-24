"""Set-up commands for Craquant staff: python -m app.cli <command> --help

Runs as the schema owner (MIGRATION_DATABASE_URL), because the app role cannot create tenants,
gates or users. Every command writes an audit event with actor type system. Temporary PINs and
backup codes are printed once and never stored in clear.
"""

import argparse
import sys
import uuid
from collections.abc import Sequence

from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import IntegrityError

from app.db import resolve_tenant_code
from app.errors import Refusal
from app.services import provisioning
from app.services.guards import SYSTEM
from app.services.tenant_settings import SETTING_NAMES, set_setting
from app.settings import get_settings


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
    user.add_argument("--site", type=uuid.UUID, help="site ID; required for a guard")
    user.add_argument("--mobile", help="required for a guard")

    for name, text in (
        ("reset-pin", "give a guard a new temporary PIN and clear a lockout"),
        ("issue-backup-code", "give a guard a one-time code to use in place of the OTP"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--tenant", required=True, help="tenant code")
        command.add_argument("--user", required=True, help="the guard's user code")

    setting = commands.add_parser("set-setting", help="change one of a client's settings")
    setting.add_argument("--tenant", required=True, help="tenant code")
    setting.add_argument("--name", required=True, choices=SETTING_NAMES)
    setting.add_argument(
        "--value", required=True, help="true or false; for country codes a list such as +91,+971"
    )
    return parser


def _show(value: bool | tuple[str, ...]) -> str:
    return str(value).lower() if isinstance(value, bool) else ",".join(value)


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
        return lines

    if args.command == "set-setting":
        old, new = set_setting(engine, tenant_id, args.name, args.value)
        return [f"{args.name}: {_show(old)} -> {_show(new)}"]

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
