"""The hosts a guard can pick. Hosts are added with app.cli until the admin screens exist."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.errors import unwrap
from app.routes.deps import EngineDep, Guard, no_store
from app.services import hosts

router = APIRouter(tags=["hosts"], dependencies=[Depends(no_store)])


class SearchIn(BaseModel):
    # In the body, not the URL: access logs print URLs, and a guard may type a mobile here.
    # Leave it out for all hosts.
    search: Annotated[str, Field(max_length=100, pattern=r"^[^\x00]*$")] | None = None
    cursor: uuid.UUID | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 50


@router.post("/hosts/search")
def search_hosts(body: SearchIn, claims: Guard, engine: EngineDep) -> hosts.HostPage:
    search = body.search.strip() if body.search else None
    return unwrap(
        hosts.list_hosts(engine, claims, search=search, cursor=body.cursor, limit=body.limit)
    )
