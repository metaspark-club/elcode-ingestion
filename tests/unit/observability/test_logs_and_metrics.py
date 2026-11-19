"""Protect observability and content isolation (doc 12 §12.3)."""

import json
import logging

import pytest

from ingestion.observability.logs import configure_logging, log_event
from ingestion.observability.metrics import Metrics


@pytest.mark.parametrize("scenario", ["allowed", "forbidden", "metrics"])
def test_observability(scenario: str, capsys: pytest.CaptureFixture[str]) -> None:
    """Protect the log field allowlist and aggregate operation metrics."""
    if scenario == "metrics":
        metrics = Metrics()
        metrics.record_operation("parse_document", "succeeded", 10, None)
        metrics.record_operation("parse_document", "succeeded", 20, None)
        metrics.record_operation("parse_document", "failed", 30, "invalid_output")
        snapshot = metrics.snapshot()
        assert snapshot["operations_total"] == [
            {"operation_type": "parse_document", "status": "succeeded", "count": 2},
            {"operation_type": "parse_document", "status": "failed", "count": 1},
        ]
        assert snapshot["duration_ms"] == {"parse_document": {"count": 3, "sum": 60, "max": 30}}
        assert snapshot["failures_total"] == {"invalid_output": 1}
        return
    configure_logging("INFO")
    logger = logging.getLogger("ingestion.test")
    if scenario == "forbidden":
        with pytest.raises(ValueError):
            log_event(logger, "test", input_text="private")
        return
    log_event(logger, "test", operation_id="op-1", duration_ms=1.5)
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1
    item = json.loads(lines[0])
    assert item["event"] == "test"
    assert item["operation_id"] == "op-1"
    assert item["duration_ms"] == 1.5
