"""The admin's dashboard and reports. The rules live in app.services.admin_reports.

GET requests: the addresses hold only ids, codes and days, never a name or a mobile.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.routes.days import DaysIn
from app.routes.deps import Admin, EngineDep, no_store
from app.routes.paging import BodyCursor, decode_cursor, encode_cursor
from app.services import admin_reports
from app.services.visitor_otp import OverrideReason

router = APIRouter(prefix="/admin", tags=["admin reports"], dependencies=[Depends(no_store)])


class ReportIn(DaysIn):
    site_id: uuid.UUID | None = None
    cursor: BodyCursor | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 50


class ApprovalsIn(ReportIn):
    state: admin_reports.ApprovalState | None = None


class OverridesIn(ReportIn):
    reason: OverrideReason | None = None


class ReportOut[Line](BaseModel):
    counts: dict[str, int] | None
    rows: list[Line]
    next_cursor: str | None


def _out[Line](report: admin_reports.Report[Line]) -> ReportOut[Line]:
    return ReportOut(
        counts=report.counts, rows=report.rows, next_cursor=encode_cursor(report.next_from)
    )


@router.get("/dashboard")
def dashboard(
    claims: Admin, engine: EngineDep, site_id: uuid.UUID | None = None
) -> admin_reports.Dashboard:
    return admin_reports.dashboard(engine, claims.tenant_id, site_id)


@router.get("/reports/approvals")
def approvals(
    wanted: Annotated[ApprovalsIn, Query()], claims: Admin, engine: EngineDep
) -> ReportOut[admin_reports.ApprovalLine]:
    return _out(
        admin_reports.approvals(
            engine,
            claims.tenant_id,
            days=(wanted.date_from, wanted.date_to),
            site_id=wanted.site_id,
            state=wanted.state,
            start=decode_cursor(wanted.cursor),
            limit=wanted.limit,
        )
    )


@router.get("/reports/overrides")
def overrides(
    wanted: Annotated[OverridesIn, Query()], claims: Admin, engine: EngineDep
) -> ReportOut[admin_reports.OverrideLine]:
    return _out(
        admin_reports.overrides(
            engine,
            claims.tenant_id,
            days=(wanted.date_from, wanted.date_to),
            site_id=wanted.site_id,
            reason=wanted.reason,
            start=decode_cursor(wanted.cursor),
            limit=wanted.limit,
        )
    )
