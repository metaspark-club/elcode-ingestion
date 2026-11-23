"""The one exception operations raise to fail with a contract error."""

from ingestion.contracts.envelope import ErrorCode, OperationError, operation_error


class OperationFailure(Exception):
    """An operation failed in a way the app should see as a structured error."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def retryable(self) -> bool:
        return self.to_error().retryable

    def to_error(self) -> OperationError:
        return operation_error(self.code, self.message)
