"""Parse a file or user-supplied replacement text."""

import asyncio
from collections.abc import Sequence
from typing import Any

from pydantic import ValidationError

from ingestion.contracts.envelope import SCHEMA_VERSION, ErrorCode, OperationType, Provenance
from ingestion.contracts.parsing import ParseDocumentInput
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationHandler
from ingestion.parsing.passages import ParseLimits
from ingestion.parsing.text_parser import TextParser
from ingestion.ports.errors import FileTooLargeError, FileUnreadableError
from ingestion.ports.files import FilePort
from ingestion.ports.parser import DocumentParser

_DEFAULT_LIMITS = ParseLimits()


def make_parse_document_handler(
    files: FilePort,
    parsers: Sequence[DocumentParser],
    limits: ParseLimits = _DEFAULT_LIMITS,
    max_file_bytes: int = 20_000_000,
) -> OperationHandler:
    async def handle(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            request = ParseDocumentInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_INPUT, "Invalid parse document input") from exc

        await ctx.raise_if_cancelled()
        parser: DocumentParser | None
        if request.text is not None:
            content = request.text.encode("utf-8")
            parser = TextParser()
        else:
            assert request.file_ref is not None and request.mime_type is not None
            try:
                content = await files.read(request.file_ref, max_file_bytes)
            except FileTooLargeError as exc:
                raise OperationFailure(ErrorCode.FILE_TOO_LARGE, "File is too large") from exc
            except FileUnreadableError as exc:
                raise OperationFailure(ErrorCode.FILE_UNREADABLE, "File is unreadable") from exc
            parser = next((item for item in parsers if item.supports(request.mime_type)), None)
        if len(content) > max_file_bytes:
            raise OperationFailure(ErrorCode.FILE_TOO_LARGE, "File is too large")

        await ctx.raise_if_cancelled()
        if parser is None:
            raise OperationFailure(ErrorCode.UNSUPPORTED_FILE_TYPE, "Unsupported file type")
        parsed = await asyncio.to_thread(parser.parse, content, limits)
        if request.text is not None:
            parsed = parsed.model_copy(update={"page_count": 1})
        if (
            len(parsed.passages) > limits.max_passages
            or any(
                len(passage.text.split()) > limits.max_passage_words for passage in parsed.passages
            )
            or (parsed.page_count is not None and parsed.page_count > limits.max_pages)
        ):
            raise OperationFailure(ErrorCode.LIMIT_EXCEEDED, "Document exceeds parsing limits")
        return HandlerOutput(
            output=parsed.model_dump(mode="json"),
            provenance=Provenance(
                operation_type=OperationType.PARSE_DOCUMENT,
                implementation=parsed.parser,
                model=None,
                model_version=None,
                schema_version=SCHEMA_VERSION,
                input_hash=ctx.input_hash,
            ),
        )

    return handle
