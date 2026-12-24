"""Development photo storage: private files under PHOTO_DIR.

Settings refuse it unless APP_ENV=local.
"""

import os
from pathlib import Path


class LocalPhotoStore:
    name = "local"

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _target(self, path: str) -> Path:
        target = (self._root / path).resolve()
        if not target.is_relative_to(self._root):
            raise ValueError("the photo path leaves the photo folder")
        return target

    def read(self, path: str) -> bytes | None:
        try:
            return self._target(path).read_bytes()
        except FileNotFoundError:
            return None

    def save(self, path: str, data: bytes) -> None:
        target = self._target(path)
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as file:
            file.write(data)
