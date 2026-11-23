"""Deterministic plain-text and Markdown parser."""

import re

from ingestion.contracts.envelope import ErrorCode
from ingestion.operations.failure import OperationFailure
from ingestion.parsing.chunking import Block, chunk_blocks
from ingestion.parsing.language import detect_language
from ingestion.parsing.passages import Locator, ParsedDocument, ParseLimits

_HEADING = re.compile(r"^(#{1,6})\s*(\S.*?)\s*$")
_MAX_BYTES = 20 * 1024 * 1024
_DEFAULT_LIMITS = ParseLimits()


def parse_text(data: bytes, limits: ParseLimits = _DEFAULT_LIMITS) -> ParsedDocument:
    """Decode text and preserve heading and paragraph locators."""
    if len(data) > _MAX_BYTES:
        raise OperationFailure(ErrorCode.FILE_TOO_LARGE, "File exceeds 20 MB")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise OperationFailure(ErrorCode.FILE_UNREADABLE, "Text is not UTF-8") from exc
    if not text.strip():
        raise OperationFailure(ErrorCode.NO_TEXT_LAYER, "No readable text")

    blocks: list[Block] = []
    heading_path: list[str] = []
    lines: list[str] = []
    paragraph = 0

    def flush() -> None:
        nonlocal paragraph
        if lines:
            paragraph += 1
            blocks.append(
                Block(
                    " ".join(lines), Locator(heading_path=heading_path.copy(), paragraph=paragraph)
                )
            )
            lines.clear()

    for line in text.splitlines():
        stripped = line.strip()
        match = _HEADING.match(stripped)
        if match:
            flush()
            heading_path = heading_path[: len(match.group(1)) - 1] + [match.group(2)]
        elif not stripped:
            flush()
        else:
            lines.append(stripped)
    flush()
    passages = chunk_blocks(blocks, limits)
    if not passages:
        raise OperationFailure(ErrorCode.NO_TEXT_LAYER, "No readable text")
    return ParsedDocument(
        passages=passages,
        language=detect_language(text),
        parser="parser.text@1.1.0",
        page_count=None,
        text_coverage=1.0,
    )
