"""In-memory file adapter."""

from ingestion.ports.errors import FileTooLargeError, FileUnreadableError


class InMemoryFiles:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = dict(files)

    async def read(self, file_ref: str, max_bytes: int) -> bytes:
        try:
            content = self.files[file_ref]
        except KeyError:
            raise FileUnreadableError(file_ref) from None
        if len(content) > max_bytes:
            raise FileTooLargeError(file_ref)
        return content
