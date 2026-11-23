"""Shared operation envelope and ingestion error codes."""

from enum import StrEnum
from typing import Final

from elcode_contracts.models import (
    ErrorInfo as OperationError,
)
from elcode_contracts.models import (
    OperationRequest as OperationRequest,
)
from elcode_contracts.models import (
    OperationResult,
    OperationState,
)
from elcode_contracts.models import (
    OperationType as OperationType,
)
from elcode_contracts.models import (
    Provenance as Provenance,
)

__all__ = [
    "INGESTION_OPERATION_TYPES",
    "SCHEMA_VERSION",
    "ErrorCode",
    "OperationError",
    "OperationRequest",
    "OperationResult",
    "OperationState",
    "OperationType",
    "Provenance",
    "operation_error",
]

SCHEMA_VERSION: Final = 2
INGESTION_OPERATION_TYPES = frozenset(
    operation for operation in OperationType if operation.value.startswith("ingestion.")
)


class ErrorCode(StrEnum):
    FILE_UNREADABLE = "file_unreadable"
    NO_TEXT_LAYER = "no_text_layer"
    UNSUPPORTED_LANGUAGE = "unsupported_language"
    UNSUPPORTED_FILE_TYPE = "unsupported_file_type"
    FILE_TOO_LARGE = "file_too_large"
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    INVALID_OUTPUT = "invalid_output"
    INVALID_REQUEST = "invalid_request"
    REQUEST_CONFLICT = "request_conflict"
    UNAUTHORIZED = "unauthorized"
    NOT_FOUND = "not_found"
    INTERNAL = "internal"


def operation_error(code: ErrorCode, message: str) -> OperationError:
    return OperationError(
        code=code, message=message, retryable=code in {ErrorCode.UNAVAILABLE, ErrorCode.INTERNAL}
    )
