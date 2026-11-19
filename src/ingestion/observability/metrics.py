"""Thread-safe, process-local aggregate metrics."""

from datetime import UTC, datetime
from threading import Lock


class Metrics:
    def __init__(self) -> None:
        self._lock = Lock()
        self._started_at = datetime.now(UTC).isoformat()
        self._operations: dict[tuple[str, str], int] = {}
        self._durations: dict[str, tuple[int, float, float]] = {}
        self._failures: dict[str, int] = {}

    def record_operation(
        self, operation_type: str, status: str, duration_ms: float, error_code: str | None
    ) -> None:
        with self._lock:
            key = (operation_type, status)
            self._operations[key] = self._operations.get(key, 0) + 1
            count, total, maximum = self._durations.get(operation_type, (0, 0.0, 0.0))
            self._durations[operation_type] = (
                count + 1,
                total + duration_ms,
                max(maximum, duration_ms),
            )
            if error_code is not None:
                self._failures[error_code] = self._failures.get(error_code, 0) + 1

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "started_at": self._started_at,
                "operations_total": [
                    {"operation_type": operation_type, "status": status, "count": count}
                    for (operation_type, status), count in self._operations.items()
                ],
                "duration_ms": {
                    operation_type: {"count": count, "sum": total, "max": maximum}
                    for operation_type, (count, total, maximum) in self._durations.items()
                },
                "failures_total": dict(self._failures),
            }
