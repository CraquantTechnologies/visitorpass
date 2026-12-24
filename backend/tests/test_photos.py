"""Photo upload and the local photo store."""

from pathlib import Path

import pytest

from app.providers.photos_local import LocalPhotoStore
from app.services.photos import PHOTO_MAX_BYTES
from tests.entry import JPEG, Entry, outcome
from tests.helpers import World


def _padded(size: int) -> bytes:
    return JPEG[:4] + b"\x00" * (size - 6) + JPEG[-2:]


def test_upload_stores_the_photo_privately(entry: Entry, tmp_path: Path) -> None:
    token = entry.photo()
    row = entry.world.rows("SELECT * FROM photo_uploads")[0]
    assert str(row.id) == token
    assert row.user_id == entry.world.guard.user_id
    assert (row.content_type, row.size_bytes, row.used_at) == ("image/jpeg", len(JPEG), None)
    assert (row.expires_at - row.created_at).total_seconds() == 3600
    assert row.storage_path == f"{entry.world.tenant_id}/{token}.jpg"
    stored = tmp_path / "photos" / row.storage_path
    assert stored.read_bytes() == JPEG
    assert stored.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    ("data", "content_type"),
    [
        (JPEG, "image/png"),
        (b"\x89PNG\r\n\x1a\n" + b"x" * 50, "image/jpeg"),
        (JPEG[:-2], "image/jpeg"),
        (b"", "image/jpeg"),
    ],
)
def test_other_files_are_refused(entry: Entry, data: bytes, content_type: str) -> None:
    assert outcome(entry.upload(data, content_type)) == (415, "photo_type_invalid")
    assert entry.world.rows("SELECT count(*) FROM photo_uploads")[0][0] == 0


def test_size_limit(entry: Entry) -> None:
    assert entry.upload(_padded(PHOTO_MAX_BYTES)).status_code == 201
    assert outcome(entry.upload(_padded(PHOTO_MAX_BYTES + 1))) == (413, "photo_too_large")
    # Far over the limit, where reading stops early.
    assert outcome(entry.upload(_padded(5 * PHOTO_MAX_BYTES))) == (413, "photo_too_large")


def test_needs_a_guard_and_a_file(world: World, entry: Entry) -> None:
    files = {"file": ("x.jpg", JPEG, "image/jpeg")}
    assert world.client.post("/api/v1/photos", files=files).status_code == 401
    entry.token = world.admin_token()
    assert outcome(entry.upload()) == (403, "forbidden")
    entry.token = Entry.begin(world, shift=False).token
    assert outcome(world.post("/photos", token=entry.token)) == (422, "validation_error")


def test_local_store_never_overwrites_or_leaves_its_folder(tmp_path: Path) -> None:
    store = LocalPhotoStore(tmp_path / "photos")
    store.save("a/b.jpg", b"1")
    with pytest.raises(FileExistsError):
        store.save("a/b.jpg", b"2")
    with pytest.raises(ValueError, match="leaves"):
        store.save("../b.jpg", b"1")
    assert not (tmp_path / "b.jpg").exists()
