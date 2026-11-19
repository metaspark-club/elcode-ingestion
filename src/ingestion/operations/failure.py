"""The one exception operations raise to fail with a contract error."""

from ingestion.contracts.envelope import ErrorCode, OperationError


class OperationFailure(Exception):
    """An operation failed in a way the app should see as a structured error."""

    def __init__(self, code: ErrorCode, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.message = message

    def to_error(self) -> OperationError:
        return OperationError(code=self.code, retryable=self.retryable, message=self.message)
