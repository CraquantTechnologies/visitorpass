"""Visitor lookup and POST /visits: OTP policy, photo, profiles and idempotency."""

import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import jwt
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import tenant_session
from app.security import VisitorOtpClaims, encode_token, utcnow
from app.services.audit import verify_chain
from tests.entry import NOTE, Entry, new_mobile, outcome
from tests.helpers import World


@pytest.fixture
def required(entry: Entry) -> Entry:
    entry.world.set("otp_at_check_in", "true")
    return entry


def _host(world: World, *, active: bool = True) -> str:
    """Host screens come later, so the owner role adds one."""
    host_id = uuid.uuid4()
    world.as_owner(
        "INSERT INTO hosts (id, tenant_id, name, active) VALUES (:id, :t, 'Asha Rao', :a)",
        id=host_id,
        t=world.tenant_id,
        a=active,
    )
    return str(host_id)


# Creating a visit


def test_policy_off_needs_no_otp(entry: Entry) -> None:
    world = entry.world
    before = len(world.actions())
    response = entry.visit(host_id=_host(world), id_type="aadhaar", id_last4="1234")
    assert response.status_code == 201
    visit = world.rows("SELECT * FROM visits")[0]
    shift = world.rows("SELECT * FROM shifts")[0]
    assert response.json() == {
        "id": str(visit.id),
        "status": "checked_in",
        "visitor_id": str(visit.visitor_id),
        "site_id": str(world.site_id),
        "gate_id": str(world.gate_id),
        "shift_id": str(shift.id),
        "host_id": str(visit.host_id),
        "otp_status_in": "not_required",
        "check_in_at": response.json()["check_in_at"],
    }
    assert (visit.status, visit.approval_method) == ("checked_in", "none")
    assert (visit.visitor_name, visit.visitor_company) == ("Meera Nair", "Nair Tools")
    assert (visit.visitor_type, visit.purpose) == ("vendor", "Quarterly service")
    assert (visit.id_type, visit.id_last4) == ("aadhaar", "1234")
    assert (visit.consent_version, visit.consent_at) == ("v1", visit.check_in_at)
    assert visit.photo_path.startswith(f"{world.tenant_id}/")
    unset = "otp_status_out check_out_at check_out_by check_out_method force_out_reason"
    assert all(getattr(visit, name) is None for name in unset.split())

    events = world.rows("SELECT * FROM audit_events ORDER BY seq")[before:]
    assert [e.action for e in events] == ["visit.created", "visit.checked_in"]
    assert {(e.entity_type, e.entity_id, e.site_id) for e in events} == {
        ("visit", visit.id, world.site_id)
    }
    where = {"gate_id": str(world.gate_id), "shift_id": str(shift.id)}
    assert events[0].payload == where | {
        "otp_status": "not_required",
        "visitor_id": str(visit.visitor_id),
        "host_id": str(visit.host_id),
    }
    assert events[1].payload == where | {"status_to": "checked_in"}
    with tenant_session(world.tenant_id, engine=world.app_engine) as session:
        assert verify_chain(session, world.tenant_id) is None


def test_policy_on_needs_a_verified_otp(required: Entry) -> None:
    assert outcome(required.visit()) == (403, "otp_required")
    assert required.count_visits() == 0
    response = required.visit(otp_token=required.otp_token())
    assert response.json()["otp_status_in"] == "verified"
    visit = required.world.rows("SELECT * FROM visits")[0]
    assert visit.otp_verified_at is not None
    assert visit.otp_override_reason is None


def test_overridden_visit_keeps_the_reason_and_the_note(required: Entry) -> None:
    required.send()
    required.send()
    token = required.override().json()["otp_token"]
    without_photo = required.body(otp_token=token)
    del without_photo["photo_token"]
    assert outcome(required.post_visit(without_photo)) == (422, "validation_error")

    assert required.visit(otp_token=token).json()["otp_status_in"] == "overridden"
    visit = required.world.rows("SELECT * FROM visits")[0]
    assert (visit.otp_override_reason, visit.otp_override_note) == ("sms_not_received", NOTE)
    assert visit.otp_verified_at is None


def test_policy_applies_at_the_time_of_the_action(entry: Entry) -> None:
    body = entry.body()
    entry.world.set("otp_at_check_in", "true")
    assert outcome(entry.post_visit(body)) == (403, "otp_required")
    assert outcome(entry.lookup()) == (403, "otp_required")
    entry.world.set("otp_at_check_in", "false")
    assert entry.post_visit(body).json()["otp_status_in"] == "not_required"
    assert entry.lookup().status_code == 200
    entry.world.set("otp_at_check_in", "true")
    assert outcome(entry.visit()) == (403, "otp_required")


def test_otp_token_is_for_one_visit_one_mobile_and_one_guard(required: Entry) -> None:
    token = required.otp_token()
    other_mobile = required.body(otp_token=token, mobile=new_mobile())
    assert outcome(required.post_visit(other_mobile)) == (403, "otp_token_invalid")
    colleague = Entry.begin(required.world, required.world.add_guard())
    colleague.mobile = required.mobile
    assert outcome(colleague.visit(otp_token=token)) == (403, "otp_token_invalid")
    assert outcome(required.visit(otp_token=required.token)) == (403, "otp_token_invalid")

    assert required.visit(otp_token=token).status_code == 201
    assert outcome(required.visit(otp_token=token)) == (403, "otp_token_invalid")
    assert outcome(required.lookup(token)) == (403, "otp_token_invalid")


def test_otp_token_lasts_fifteen_minutes(required: Entry) -> None:
    token = required.otp_token()
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["exp"] - claims["iat"] == 15 * 60
    assert required.mobile not in json.dumps(claims)
    expired = encode_token(
        VisitorOtpClaims(
            tenant_id=required.world.tenant_id,
            user_id=required.world.guard.user_id,
            challenge_id=uuid.UUID(claims["challenge_id"]),
            overridden=False,
        ),
        utcnow(),
    )
    assert outcome(required.visit(otp_token=expired)) == (403, "otp_token_invalid")


def test_a_visit_needs_an_open_shift(world: World) -> None:
    entry = Entry.begin(world, shift=False)
    assert outcome(entry.visit()) == (409, "no_open_shift")
    world.post("/shifts/start", {"gate_id": str(world.gate_id)}, entry.token)
    body = entry.body()
    world.post("/shifts/end", token=entry.token)
    assert outcome(entry.post_visit(body)) == (409, "no_open_shift")
    assert entry.count_visits() == 0


def test_photo_works_once_for_its_own_guard_until_it_expires(entry: Entry) -> None:
    world, photo = entry.world, entry.photo()
    colleague = Entry.begin(world, world.add_guard())
    assert outcome(colleague.visit(photo_token=photo)) == (409, "photo_invalid")
    assert entry.visit(photo_token=photo).status_code == 201
    entry.everyone_leaves()
    assert outcome(entry.visit(photo_token=photo)) == (409, "photo_invalid")
    assert outcome(entry.visit(photo_token=str(uuid.uuid4()))) == (409, "photo_invalid")

    late = entry.photo()
    world.as_owner("UPDATE photo_uploads SET expires_at = now() - interval '1 second'")
    assert outcome(entry.visit(photo_token=late)) == (409, "photo_invalid")
    assert entry.count_visits() == 1


def test_a_refused_visit_uses_nothing_up(required: Entry) -> None:
    body = required.body(otp_token=required.otp_token(), host_id=str(uuid.uuid4()))
    key = str(uuid.uuid4())
    assert outcome(required.post_visit(body, key)) == (404, "host_not_found")
    body["host_id"] = None
    assert required.post_visit(body, key).status_code == 201


def test_host_must_be_active(entry: Entry) -> None:
    inactive = _host(entry.world, active=False)
    assert outcome(entry.visit(host_id=inactive)) == (404, "host_not_found")


@pytest.mark.parametrize(
    "changes",
    [
        {"consent_accepted": False},
        {"consent_accepted": None},
        {"consent_version": ""},
        {"visitor_name": "  "},
        {"visitor_name": "a\x00b"},
        {"visitor_type": "friend"},
        {"purpose": ""},
        {"id_type": "aadhaar"},
        {"id_last4": "1234"},
        {"id_type": "aadhaar", "id_last4": "123456789012"},
        {"id_type": "pan", "id_last4": "91K"},
        {"id_type": "pan", "id_last4": "12-4"},
        {"id_type": "pan", "id_last4": "12 4"},
        {"id_type": "pan", "id_last4": "391K\n"},
        {"id_type": "pan", "id_last4": "१२३४"},
        {"id_type": "pan", "id_last4": "391\u0131"},  # upper() makes this a plain I
        {"id_type": "123456789012", "id_last4": "9012"},
    ],
)
def test_invalid_fields_are_refused(entry: Entry, changes: dict[str, object]) -> None:
    body = entry.body(photo_token=str(uuid.uuid4()), **changes)
    assert outcome(entry.post_visit(body)) == (422, "validation_error")


@pytest.mark.parametrize(
    ("typed", "stored"), [("7391", "7391"), ("391K", "391K"), ("391k", "391K")]
)
def test_id_last4_takes_letters_and_digits(entry: Entry, typed: str, stored: str) -> None:
    body, key = entry.body(id_type="pan", id_last4=typed), str(uuid.uuid4())
    first = entry.post_visit(body, key)
    assert first.status_code == 201
    assert entry.world.rows("SELECT id_last4 FROM visits")[0].id_last4 == stored
    # A retry in capitals is the same request.
    again = entry.post_visit(body | {"id_last4": stored}, key)
    assert (again.status_code, again.json()) == (201, first.json())


@pytest.mark.parametrize("value", ["391k", "12-4", "91K", "7391K"])
def test_the_database_checks_id_last4_too(entry: Entry, value: str) -> None:
    assert entry.visit(id_type="pan", id_last4="391K").status_code == 201
    with pytest.raises(IntegrityError, match="visits_id_last4_check"):
        entry.world.as_owner("UPDATE visits SET id_last4 = :v", v=value)


def test_tenant_in_the_body_is_ignored(entry: Entry) -> None:
    assert entry.visit(tenant_id=str(uuid.uuid4()), status="approved").status_code == 201
    visit = entry.world.rows("SELECT * FROM visits")[0]
    assert (visit.tenant_id, visit.status) == (entry.world.tenant_id, "checked_in")


# Profiles and lookup


def test_profiles_are_reused_and_visits_keep_their_snapshot(entry: Entry) -> None:
    first = entry.visit().json()
    # The same mobile and name is the same person; the company is brought up to date.
    entry.everyone_leaves()
    again = entry.visit(visitor_name="meera nair", visitor_company="New Co").json()
    assert again["visitor_id"] == first["visitor_id"]
    # Someone else with the same mobile is a new profile.
    other = entry.visit(visitor_name="Anil Nair", visitor_company=None).json()
    assert other["visitor_id"] != first["visitor_id"]

    rows = entry.world.rows("SELECT visitor_name, visitor_company FROM visits ORDER BY check_in_at")
    assert [tuple(r) for r in rows] == [
        ("Meera Nair", "Nair Tools"),
        ("meera nair", "New Co"),
        ("Anil Nair", None),
    ]
    entry.everyone_leaves()
    chosen = entry.visit(visitor_id=first["visitor_id"], visitor_name="M. Nair").json()
    assert chosen["visitor_id"] == first["visitor_id"]
    profiles = entry.world.rows("SELECT name, company FROM visitors ORDER BY name")
    assert [tuple(p) for p in profiles] == [("Anil Nair", None), ("Meera Nair", "Nair Tools")]


def test_a_profile_of_another_mobile_is_refused(entry: Entry) -> None:
    visitor_id = entry.visit().json()["visitor_id"]
    response = entry.visit(visitor_id=visitor_id, mobile=new_mobile())
    assert outcome(response) == (404, "visitor_not_found")


def test_lookup_without_otp_gives_names_only(entry: Entry) -> None:
    assert entry.lookup().json() == {"visitors": []}
    visitor_id = entry.visit().json()["visitor_id"]
    entry.everyone_leaves()
    typed = entry.mobile.removeprefix("+91")
    assert entry.lookup(mobile=typed).json() == {
        "visitors": [{"id": visitor_id, "name": "Meera Nair", "company": None, "inside": None}]
    }
    assert entry.lookup(mobile=new_mobile()).json() == {"visitors": []}


def test_lookup_with_otp_required(entry: Entry) -> None:
    visitor_id = entry.visit().json()["visitor_id"]
    entry.everyone_leaves()
    entry.world.set("otp_at_check_in", "true")
    assert outcome(entry.lookup()) == (403, "otp_required")
    assert outcome(entry.lookup("nonsense")) == (403, "otp_token_invalid")
    token = entry.otp_token()
    assert outcome(entry.lookup(token, mobile=new_mobile())) == (403, "otp_token_invalid")
    expected = [{"id": visitor_id, "name": "Meera Nair", "company": "Nair Tools", "inside": None}]
    assert entry.lookup(token).json()["visitors"] == expected
    # Looking up does not use the token.
    assert entry.visit(otp_token=token).status_code == 201
    entry.everyone_leaves()
    entry.send()
    entry.send()
    overridden = entry.override().json()["otp_token"]
    # An override does not prove the mobile, so it gives names only.
    names_only = [{"id": visitor_id, "name": "Meera Nair", "company": None, "inside": None}]
    assert entry.lookup(overridden).json()["visitors"] == names_only


# Idempotency


def test_a_retry_returns_the_same_visit(required: Entry) -> None:
    body, key = required.body(otp_token=required.otp_token()), str(uuid.uuid4())
    first = required.post_visit(body, key)
    assert first.status_code == 201
    events = len(required.world.actions())
    # Also after the shift ended: the first answer still stands.
    required.world.post("/shifts/end", token=required.token)
    again = required.post_visit(dict(reversed(body.items())), key)
    assert (again.status_code, again.json()) == (201, first.json())
    assert required.count_visits() == 1
    assert len(required.world.actions()) == events + 1  # shift.ended only


def test_same_key_with_another_body_is_refused(entry: Entry) -> None:
    body, key = entry.body(), str(uuid.uuid4())
    assert entry.post_visit(body, key).status_code == 201
    changed = body | {"visitor_name": "Someone Else"}
    assert outcome(entry.post_visit(changed, key)) == (409, "idempotency_key_reused")
    assert entry.count_visits() == 1


def test_parallel_retries_make_one_visit(entry: Entry) -> None:
    body, key = entry.body(), str(uuid.uuid4())
    with ThreadPoolExecutor(4) as pool:
        responses = list(pool.map(lambda _: entry.post_visit(body, key), range(4)))
    assert {r.status_code for r in responses} == {201}
    assert len({r.json()["id"] for r in responses}) == 1
    assert entry.count_visits() == 1


def test_an_expired_key_never_makes_a_second_visit(entry: Entry) -> None:
    body, key = entry.body(), str(uuid.uuid4())
    entry.post_visit(body, key)
    left = entry.world.rows(
        "SELECT extract(epoch FROM expires_at - created_at) AS s FROM idempotency_keys"
    )
    assert left[0].s == 24 * 3600
    entry.world.as_owner("UPDATE idempotency_keys SET expires_at = now() - interval '1 second'")
    assert outcome(entry.post_visit(body, key)) == (409, "idempotency_key_expired")
    assert entry.count_visits() == 1


def test_keys_belong_to_one_guard(entry: Entry) -> None:
    key = str(uuid.uuid4())
    colleague = Entry.begin(entry.world, entry.world.add_guard())
    assert entry.post_visit(entry.body(), key).status_code == 201
    assert colleague.post_visit(colleague.body(), key).status_code == 201


@pytest.mark.parametrize("key", [None, "short", "has space in it", "x" * 65])
def test_the_key_is_required_and_checked(entry: Entry, key: str | None) -> None:
    headers = {} if key is None else {"Idempotency-Key": key}
    response = entry.world.post("/visits", entry.body(), entry.token, headers)
    assert outcome(response) == (422, "validation_error")


def test_stored_response_and_audit_hold_no_personal_data(required: Entry) -> None:
    required.send()
    required.send()
    token = required.override().json()["otp_token"]
    assert required.visit(otp_token=token, id_type="pan", id_last4="391k").status_code == 201
    with tenant_session(required.world.tenant_id, engine=required.world.app_engine) as session:
        stored = session.execute(
            text(
                "SELECT (SELECT string_agg(payload::text, ' ') FROM audit_events) || "
                "(SELECT string_agg(k::text, ' ') FROM idempotency_keys k)"
            )
        ).scalar_one()
    for personal in (
        required.mobile[3:],
        "Meera",
        "Nair",
        "Quarterly",
        NOTE,
        "pan",
        "391K",
        "391k",
    ):
        assert personal not in stored
