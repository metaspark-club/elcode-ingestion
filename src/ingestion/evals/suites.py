"""Run datasets through the actual operation handlers."""

from dataclasses import dataclass
from typing import Any

from ingestion.adapters.fakes.model import ScriptedModel
from ingestion.agents.a1_classify.agent import make_classify_handler
from ingestion.agents.a2_extract.agent import make_extract_handler
from ingestion.agents.a8_screen.agent import make_screen_handler
from ingestion.contracts.envelope import OperationRequest, OperationType
from ingestion.evals.datasets import EvalCase
from ingestion.evals.metrics import classify_metrics, extract_metrics, injection_metrics
from ingestion.operations.context import OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.ports.model import ModelPort
from ingestion.prompts.registry import PromptRegistry


@dataclass
class SuiteResult:
    name: str
    metrics: dict[str, float]
    errors: list[dict[str, str]]
    case_count: int


async def run_suite(
    name: str, cases: list[EvalCase], model: ModelPort | None, prompts: PromptRegistry
) -> SuiteResult:
    factories = {
        "injection": (OperationType.SCREEN_PASSAGES, make_screen_handler),
        "classify": (OperationType.CLASSIFY_SOURCE, make_classify_handler),
        "extract": (OperationType.EXTRACT_EVIDENCE, make_extract_handler),
    }
    if name not in factories:
        raise ValueError(f"unknown suite: {name}")
    operation, factory = factories[name]
    outputs: list[dict[str, Any] | None] = []
    errors: list[dict[str, str]] = []
    for case in cases:
        if model is None:
            if case.fake_output is None:
                raise ValueError(f"case {case.id!r} has no fake_output")
            case_model: ModelPort = ScriptedModel([case.fake_output, case.fake_output])
        else:
            case_model = model
        store = InMemoryOperationStore()
        request = OperationRequest(
            request_id=case.id,
            operation_type=operation,
            brand_id="eval-brand",
            snapshot_id="eval-snapshot",
            input_hash="eval",
            input=case.input,
        )
        record, _ = await store.create(request)
        ctx = OperationContext(
            record.operation_id, case.id, "eval-brand", "eval-snapshot", "eval", store
        )
        try:
            output = await factory(case_model, prompts)(ctx, case.input)
            outputs.append(output.output)
        except OperationFailure as exc:
            outputs.append(None)
            errors.append({"id": case.id, "code": exc.code.name})
    if name == "injection":
        metrics = injection_metrics(
            [set(c.expected["flagged"]) for c in cases],
            [
                {item["passage"] for item in o["results"] if item["instruction_like"]}
                if o is not None
                else set()
                for o in outputs
            ],
            [{p["label"] for p in c.input.get("passages", [])} for c in cases],
        )
    elif name == "classify":
        metrics = classify_metrics(
            [(c.expected["document_type"], c.expected["language_supported"]) for c in cases],
            [
                (o["document_type"], o["language_supported"]) if o is not None else None
                for o in outputs
            ],
        )
    else:
        metrics = extract_metrics(
            [
                (
                    c.expected["facts"],
                    o["items"] if o is not None else [],
                    {p["label"]: p["text"] for p in c.input.get("passages", [])},
                    o["dropped_items"] if o is not None else 0,
                    c.expected.get("allowed", []),
                )
                for c, o in zip(cases, outputs, strict=True)
            ]
        )
    return SuiteResult(name, metrics, errors, len(cases))
