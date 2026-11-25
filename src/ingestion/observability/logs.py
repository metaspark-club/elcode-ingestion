"""Structured events with an explicit, content-free field allowlist."""

import json
import logging
import sys
from datetime import UTC, datetime

_FIELDS = frozenset(
    {
        "operation_id",
        "request_id",
        "operation_type",
        "brand_id",
        "status",
        "duration_ms",
        "error_code",
        "reason",
        "attempt",
        "kept",
        "dropped",
        "vocabulary_supplied",
    }
)


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        payload.update(getattr(record, "event_fields", {}))
        return json.dumps(payload, ensure_ascii=True)


def configure_logging(level: str) -> None:
    """Install exactly one of our stderr handlers without removing other handlers."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_ingestion_json", False):
            root.removeHandler(handler)
            handler.close()
    handler = logging.StreamHandler(sys.stderr)
    handler._ingestion_json = True  # type: ignore[attr-defined]  # mark only our handler
    handler.setFormatter(_JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level.upper())


def log_event(
    logger: logging.Logger, event: str, **fields: str | int | float | bool | None
) -> None:
    """Log only explicitly permitted scalar metadata."""
    if fields.keys() - _FIELDS:
        raise ValueError("unknown log field")
    if any(not isinstance(value, (str, int, float, bool, type(None))) for value in fields.values()):
        raise ValueError("invalid log field value")
    logger.info(event, extra={"event_fields": fields})
