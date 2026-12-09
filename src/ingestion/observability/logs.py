"""Structured events with an explicit, content-free field allowlist."""

import json
import logging
import os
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
        "error_type",
        "error_location",
        "attempt",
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


def _check_fields(fields: dict[str, str | int | float | bool | None]) -> None:
    if fields.keys() - _FIELDS:
        raise ValueError("unknown log field")
    if any(not isinstance(value, (str, int, float, bool, type(None))) for value in fields.values()):
        raise ValueError("invalid log field value")


def log_event(
    logger: logging.Logger, event: str, **fields: str | int | float | bool | None
) -> None:
    """Log only explicitly permitted scalar metadata."""
    _check_fields(fields)
    logger.info(event, extra={"event_fields": fields})


def log_failure(
    logger: logging.Logger,
    event: str,
    exc: BaseException,
    **fields: str | int | float | bool | None,
) -> None:
    """Log an unexpected error without its message, which may contain request content.

    Records what failed (the exception class) and where (file, line and function of the
    innermost frame), so an "internal error" can be traced without exposing brand data.
    """
    tb = exc.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    location = (
        f"{os.path.basename(tb.tb_frame.f_code.co_filename)}:{tb.tb_lineno}"
        f" in {tb.tb_frame.f_code.co_name}"
        if tb is not None
        else None
    )
    fields = {**fields, "error_type": type(exc).__name__, "error_location": location}
    _check_fields(fields)
    logger.error(event, extra={"event_fields": fields})
