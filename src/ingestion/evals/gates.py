"""Compare measured metrics against configured thresholds."""

from dataclasses import dataclass
from typing import Any

from ingestion.evals.suites import SuiteResult


@dataclass
class GateResult:
    suite: str
    metric: str
    value: float
    threshold: float
    direction: str
    passed: bool
    placeholder: bool


def check_gates(results: list[SuiteResult], gates: dict[str, Any]) -> list[GateResult]:
    checks: list[GateResult] = []
    for result in results:
        for metric, config in gates[result.name].items():
            direction = "min" if "min" in config else "max"
            threshold = float(config[direction])
            value = result.metrics[metric]
            passed = value >= threshold if direction == "min" else value <= threshold
            checks.append(
                GateResult(
                    result.name,
                    metric,
                    value,
                    threshold,
                    direction,
                    passed,
                    bool(config.get("placeholder", False)),
                )
            )
    return checks
