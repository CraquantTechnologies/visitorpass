"""Link tokens, mobiles, names and notes never reach logs, the audit trail or error replies."""

import logging

import pytest

from tests.approval import HOST_MOBILE, Approval
from tests.entry import Entry, outcome
from tests.test_auth_isolation import TABLES as AUTH_TABLES
from tests.test_visit_isolation import TABLES as VISIT_TABLES

HOST_NOTE = "Tell them to come on Monday"


def test_nothing_personal_is_logged_or_audited(
    entry: Entry, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    approval = Approval.begin(entry)
    world, tokens = approval.world, []
    visit_id = approval.ask()
    tokens.append(approval.sms.token)
    approval.a_minute_later()
    approval.sms.fail = True
    approval.resend(visit_id)
    tokens.append(approval.sms.token)
    approval.sms.fail = False
    approval.a_minute_later()
    approval.overdue()
    approval.status(visit_id)
    approval.resend(visit_id)
    tokens.append(approval.sms.token)
    assert len(set(tokens)) == 3
    assert approval.view().status_code == 200
    replies = [
        approval.view(tokens[0]).text,
        approval.decide(token=tokens[2] + "x" * 60).text,
        approval.decide("approve", note=HOST_NOTE).text,
        approval.decide(tokens[2]).text,
    ]
    assert approval.decide("reject", note=HOST_NOTE).status_code == 200
    replies.append(approval.decide().text)
    assert "SMS provider fake failed" in caplog.text
    assert approval.listed("rejected") == [visit_id]
    assert outcome(world.post("/hosts/search", {"search": "Asha Rao"}, entry.token))[0] == 200

    printed = capfd.readouterr()
    output = "\n".join([caplog.text, printed.out, printed.err, *replies])
    kept = "\n".join(
        world.rows(f"SELECT string_agg(t::text, ' ') AS s FROM {table} t")[0].s or ""  # noqa: S608
        for table in ("audit_events", "idempotency_keys", "approval_links")
    )
    personal = (HOST_NOTE, "Asha Rao", "Meera Nair", "Nair Tools", "Quarterly service")
    for secret in (*tokens, *personal, HOST_MOBILE[3:], entry.mobile[3:]):
        assert secret not in output
        assert secret not in kept
    # The token is not stored anywhere at all.
    everything = "\n".join(
        world.rows(f"SELECT string_agg(t::text, ' ') AS s FROM {table} t")[0].s or ""  # noqa: S608
        for table in (*AUTH_TABLES, *VISIT_TABLES, "visit_approvals", "approval_links")
    )
    assert HOST_NOTE in everything
    for token in tokens:
        assert token not in everything


def test_the_sms_never_holds_the_visitors_mobile(entry: Entry) -> None:
    approval = Approval.begin(entry)
    digits = entry.mobile.removeprefix("+91")
    # Even if the guard types it as the name, company and purpose.
    approval.ask(visitor_name=digits, visitor_company=digits, purpose=digits)
    to, params = approval.sms.links[0]
    assert to == HOST_MOBILE
    assert digits not in " ".join(params.values())
