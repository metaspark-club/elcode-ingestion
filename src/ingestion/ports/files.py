"""File access interface."""

from typing import Protocol


class FilePort(Protocol):
    async def read(self, file_ref: str, max_bytes: int) -> bytes:
        """Read a file, raising FileUnreadableError or FileTooLargeError."""
        ...
