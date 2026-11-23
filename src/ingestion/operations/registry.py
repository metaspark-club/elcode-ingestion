"""Registry of supported operation handlers."""

from collections.abc import Awaitable, Callable
from typing import Any

from elcode_contracts import models as shared
from pydantic import BaseModel, ValidationError

from ingestion.contracts.envelope import OperationRequest, OperationType
from ingestion.operations.context import HandlerOutput, OperationContext

OperationHandler = Callable[[OperationContext, dict[str, Any]], Awaitable[HandlerOutput]]

_INPUTS: dict[OperationType, type[BaseModel]] = {
    OperationType.ingestion_parse_document: shared.IngestionParseDocumentInput,
    OperationType.ingestion_screen_passages: shared.IngestionScreenPassagesInput,
    OperationType.ingestion_classify_source: shared.IngestionClassifySourceInput,
    OperationType.ingestion_extract_evidence: shared.IngestionExtractEvidenceInput,
    OperationType.ingestion_describe_photo: shared.IngestionDescribePhotoInput,
    OperationType.ingestion_embed_texts: shared.IngestionEmbedTextsInput,
    OperationType.ingestion_detect_conflicts: shared.IngestionDetectConflictsInput,
    OperationType.ingestion_generate_questions: shared.IngestionGenerateQuestionsInput,
    OperationType.ingestion_analyse_answers: shared.IngestionAnalyseAnswersInput,
    OperationType.ingestion_suggest_answers: shared.IngestionSuggestAnswersInput,
}


# The generated models use None for some omitted properties whose wire types are non-null.
_NON_NULL_FIELDS = {
    OperationType.ingestion_describe_photo: ("mood_words", "pillar_names"),
    OperationType.ingestion_extract_evidence: ("section_hints",),
    OperationType.ingestion_generate_questions: ("conflicts", "already_asked"),
    OperationType.ingestion_suggest_answers: ("known_gaps",),
}
_NON_NULL_ITEM_FIELDS = {
    OperationType.ingestion_extract_evidence: (("passages", "locator"),),
    OperationType.ingestion_generate_questions: (
        ("conflicts", "suggested_question"),
        ("gaps", "known_context"),
    ),
    OperationType.ingestion_suggest_answers: (("questions", "options"),),
}


def _has_explicit_null(request: OperationRequest) -> bool:
    data = request.input
    operation = request.operation_type
    return any(
        key in data and data[key] is None for key in _NON_NULL_FIELDS.get(operation, ())
    ) or any(
        key in item and item[key] is None
        for collection, key in _NON_NULL_ITEM_FIELDS.get(operation, ())
        for item in (data.get(collection) or [])
    )


class OperationRegistry:
    def __init__(self) -> None:
        self._handlers: dict[OperationType, OperationHandler] = {}

    def register(self, operation_type: OperationType, handler: OperationHandler) -> None:
        if operation_type not in _INPUTS:
            raise ValueError(f"not an ingestion operation: {operation_type}")
        if operation_type in self._handlers:
            raise ValueError(f"operation already registered: {operation_type}")
        self._handlers[operation_type] = handler

    def get(self, operation_type: OperationType) -> OperationHandler | None:
        return self._handlers.get(operation_type)

    def input_error(self, request: OperationRequest) -> str | None:
        try:
            _INPUTS[request.operation_type].model_validate(request.input)
        except ValidationError:
            return "operation input does not match the contract"
        if _has_explicit_null(request):
            return "operation input does not match the contract"
        return None

    def types(self) -> set[OperationType]:
        return set(self._handlers)
