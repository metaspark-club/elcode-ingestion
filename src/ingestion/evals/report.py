"""Write machine-readable results and render gate comparisons."""

import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from ingestion.evals.gates import GateResult
from ingestion.evals.suites import SuiteResult


def write_report(result: SuiteResult, gates: list[GateResult], out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    path = out / f"{result.name}-{timestamp}.json"
    path.write_text(
        json.dumps({"suite": asdict(result), "gates": [asdict(g) for g in gates]}, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def markdown(gates: list[GateResult], results: list[SuiteResult]) -> str:
    rows = ["| Suite | Metric | Value | Gate | Result |", "| --- | --- | ---: | ---: | --- |"]
    for gate in gates:
        marker = " (placeholder)" if gate.placeholder else ""
        rows.append(
            f"| {gate.suite} | {gate.metric} | {gate.value:.3f} | "
            f"{gate.direction} {gate.threshold:.3f}{marker} | "
            f"{'PASS' if gate.passed else 'FAIL'} |"
        )
    for result in results:
        gated = {gate.metric for gate in gates if gate.suite == result.name}
        for metric, value in result.metrics.items():
            if metric not in gated:
                rows.append(f"| {result.name} | {metric} | {value:.3f} | — | not gated |")
    return "\n".join(rows)
