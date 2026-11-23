"""Parse a file or user-supplied replacement text."""

import asyncio
from collections.abc import Sequence
from typing import Any

from elcode_contracts.models import IngestionParseDocumentText
from pydantic import ValidationError

from ingestion.contracts.envelope import ErrorCode, Provenance
from ingestion.contracts.parsing import ParseDocumentInput, ParseDocumentOutput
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
            request = ParseDocumentInput.model_validate(data).root
        except ValidationError as exc:
            raise OperationFailure(
                ErrorCode.INVALID_REQUEST, "Invalid parse document input"
            ) from exc

        await ctx.set_stage("parsing", 0)
        await ctx.raise_if_cancelled()
        parser: DocumentParser | None
        if isinstance(request, IngestionParseDocumentText):
            content = request.text.encode("utf-8")
            parser = TextParser()
        else:
            try:
                content = await files.read(request.file_url.root, max_file_bytes)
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
        if isinstance(request, IngestionParseDocumentText):
            parsed = parsed.model_copy(update={"page_count": 1})
        if (
            len(parsed.passages) > limits.max_passages
            or any(
                len(passage.text.split()) > limits.max_passage_words for passage in parsed.passages
            )
            or (parsed.page_count is not None and parsed.page_count > limits.max_pages)
        ):
            raise OperationFailure(ErrorCode.FILE_TOO_LARGE, "Document exceeds parsing limits")
        return HandlerOutput(
            output=ParseDocumentOutput.model_validate(parsed.model_dump()).model_dump(mode="json"),
            provenance=Provenance.model_validate(
                {
                    "prompt_version": None,
                    "model": None,
                    "pipeline_version": parsed.parser,
                    "calls": [],
                }
            ),
        )

    return handle
