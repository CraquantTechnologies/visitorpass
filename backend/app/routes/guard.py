"""What the guard app reads after sign-in. Both endpoints are read-only."""

from fastapi import APIRouter, Depends

from app.errors import unwrap
from app.routes.deps import EngineDep, Guard, no_store
from app.services import shifts

router = APIRouter(tags=["guard"], dependencies=[Depends(no_store)])


@router.get("/me")
def me(claims: Guard, engine: EngineDep) -> shifts.GuardStatus:
    return unwrap(shifts.guard_status(engine, claims.tenant_id, claims.user_id))


@router.get("/gates")
def gates(claims: Guard, engine: EngineDep) -> list[shifts.GateInfo]:
    return unwrap(shifts.list_gates(engine, claims.tenant_id, claims.user_id))
