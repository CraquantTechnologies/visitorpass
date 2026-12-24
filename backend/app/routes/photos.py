"""Photo upload. The rules live in app.services.photos."""

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import APIRouter, Depends, Request, Response, UploadFile
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException
from starlette.types import Message

from app.errors import ApiError, unwrap
from app.routes.deps import EngineDep, Guard, PhotoStoreDep, no_store
from app.services import photos

# The photo plus room for the multipart headers around it.
MAX_BODY_BYTES = photos.PHOTO_MAX_BYTES + 8 * 1024


class _CappedRoute(APIRoute):
    """Stops reading an upload at the limit, instead of storing it all and then refusing it.

    FastAPI's own max_body_size answers in plain text, without a code the app can translate.
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def capped_handle(request: Request) -> Response:
            received = 0

            async def receive() -> Message:
                nonlocal received
                message = await request.receive()
                received += len(message.get("body", b""))
                if received > MAX_BODY_BYTES:
                    raise HTTPException(413)
                return message

            try:
                return await handle(Request(request.scope, receive))
            except HTTPException:
                if received > MAX_BODY_BYTES:
                    raise ApiError(photos.PHOTO_TOO_LARGE) from None
                raise

        return capped_handle


router = APIRouter(tags=["photos"], dependencies=[Depends(no_store)], route_class=_CappedRoute)


@router.post("/photos", status_code=201)
def upload(
    file: UploadFile, claims: Guard, engine: EngineDep, store: PhotoStoreDep
) -> photos.PhotoToken:
    data = file.file.read(photos.PHOTO_MAX_BYTES + 1)
    return unwrap(photos.store_photo(engine, store, claims, file.content_type, data))
