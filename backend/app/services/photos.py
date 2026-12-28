"""Photo upload: the photo is stored first and a visit then uses its token once."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db import tenant_session
from app.errors import Refusal
from app.models import PhotoUpload
from app.providers.photos import PhotoStore
from app.providers.photos_local import LocalPhotoStore
from app.security import AccessClaims, utcnow
from app.services.guards import SESSION_ENDED, signed_in_guard
from app.settings import get_settings

PHOTO_MAX_BYTES = 500 * 1024
JPEG = "image/jpeg"

PHOTO_TOO_LARGE = Refusal(413, "photo_too_large")
PHOTO_TYPE_INVALID = Refusal(415, "photo_type_invalid")
PHOTO_INVALID = Refusal(409, "photo_invalid")


@dataclass(frozen=True)
class PhotoToken:
    photo_token: uuid.UUID
    expires_at: datetime


@lru_cache
def get_photo_store() -> PhotoStore:
    settings = get_settings()
    stores = {"local": LocalPhotoStore}
    return stores[settings.photo_backend](settings.photo_dir)


def _is_jpeg(content_type: str | None, data: bytes) -> bool:
    """A cheap check of the type and the first and last bytes. It does not decode the image."""
    return content_type == JPEG and data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")


def store_photo(
    engine: Engine, store: PhotoStore, claims: AccessClaims, content_type: str | None, data: bytes
) -> PhotoToken | Refusal:
    if len(data) > PHOTO_MAX_BYTES:
        return PHOTO_TOO_LARGE
    if not _is_jpeg(content_type, data):
        return PHOTO_TYPE_INVALID
    now = utcnow()
    photo_id = uuid.uuid4()
    with tenant_session(claims.tenant_id, engine=engine) as session:
        if signed_in_guard(session, claims) is None:
            return SESSION_ENDED
        photo = PhotoUpload(
            id=photo_id,
            tenant_id=claims.tenant_id,
            created_at=now,
            user_id=claims.user_id,
            storage_path=f"{claims.tenant_id}/{photo_id}.jpg",
            content_type=JPEG,
            size_bytes=len(data),
            expires_at=now + timedelta(minutes=get_settings().photo_ttl_minutes),
        )
        session.add(photo)
        session.flush()
        # Last, so a failed save leaves no row. A failed commit leaves a file for the cleanup.
        store.save(photo.storage_path, data)
        return PhotoToken(photo_token=photo.id, expires_at=photo.expires_at)


def usable_photo(
    session: Session, claims: AccessClaims, token: uuid.UUID, now: datetime
) -> PhotoUpload | None:
    """This guard's unused, unexpired photo, locked so that only one visit can take it."""
    return session.scalars(
        select(PhotoUpload)
        .where(
            PhotoUpload.id == token,
            PhotoUpload.user_id == claims.user_id,
            PhotoUpload.used_at.is_(None),
            PhotoUpload.expires_at > now,
        )
        .with_for_update()
    ).one_or_none()
