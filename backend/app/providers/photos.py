"""Photo storage interface. Azure Blob arrives with the deployment step."""

from typing import Protocol


class PhotoStore(Protocol):
    name: str

    def save(self, path: str, data: bytes) -> None:
        """Store a new photo under a path the app made up. Never overwrites."""
        ...
