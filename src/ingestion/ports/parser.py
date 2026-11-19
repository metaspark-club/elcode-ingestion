"""Synchronous document parser interface."""

from typing import Protocol

from ingestion.parsing.passages import ParsedDocument, ParseLimits


class DocumentParser(Protocol):
    def supports(self, mime_type: str) -> bool:
        """Return whether this parser handles the MIME type."""
        ...

    def parse(self, data: bytes, limits: ParseLimits) -> ParsedDocument:
        """Parse bytes deterministically within the given limits."""
        ...
