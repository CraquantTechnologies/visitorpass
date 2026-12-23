import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from app.errors import unwrap
from app.routes.deps import EngineDep, Guard
from app.services import shifts

router = APIRouter(prefix="/shifts", tags=["shifts"])


class ShiftStartIn(BaseModel):
    gate_id: uuid.UUID


@router.post("/start")
def start(body: ShiftStartIn, claims: Guard, engine: EngineDep) -> shifts.ShiftInfo:
    return unwrap(shifts.start_shift(engine, claims.tenant_id, claims.user_id, body.gate_id))


@router.post("/end")
def end(claims: Guard, engine: EngineDep) -> shifts.ShiftInfo:
    return unwrap(shifts.end_shift(engine, claims.tenant_id, claims.user_id))
