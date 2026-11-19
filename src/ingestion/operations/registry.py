"""Registry of supported operation handlers."""

from collections.abc import Awaitable, Callable
from typing import Any

from ingestion.contracts.envelope import OperationType
from ingestion.operations.context import HandlerOutput, OperationContext

OperationHandler = Callable[[OperationContext, dict[str, Any]], Awaitable[HandlerOutput]]


class OperationRegistry:
    def __init__(self) -> None:
        self._handlers: dict[OperationType, OperationHandler] = {}

    def register(self, operation_type: OperationType, handler: OperationHandler) -> None:
        if operation_type in self._handlers:
            raise ValueError(f"operation already registered: {operation_type}")
        self._handlers[operation_type] = handler

    def get(self, operation_type: OperationType) -> OperationHandler | None:
        return self._handlers.get(operation_type)

    def types(self) -> set[OperationType]:
        return set(self._handlers)
