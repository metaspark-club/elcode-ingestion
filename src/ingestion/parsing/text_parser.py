"""Plain text and Markdown implementation of the document parser port."""

from ingestion.parsing.passages import ParsedDocument, ParseLimits
from ingestion.parsing.text import parse_text


class TextParser:
    def supports(self, mime_type: str) -> bool:
        return mime_type in {"text/plain", "text/markdown"}

    def parse(self, data: bytes, limits: ParseLimits) -> ParsedDocument:
        return parse_text(data, limits)
