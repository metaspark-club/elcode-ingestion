"""Run datasets through the actual operation handlers."""

import json
from dataclasses import dataclass
from hashlib import sha256
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from ingestion.adapters.fakes.model import ScriptedModel
from ingestion.agents.a1_classify.agent import make_classify_handler
from ingestion.agents.a2_extract.agent import make_extract_handler
from ingestion.agents.a8_screen.agent import make_screen_handler
from ingestion.contracts.envelope import SCHEMA_VERSION, OperationRequest, OperationType
from ingestion.evals.datasets import EvalCase
from ingestion.evals.metrics import classify_metrics, extract_metrics, injection_metrics
from ingestion.operations.context import OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.ports.errors import ModelError
from ingestion.ports.model import ModelPort
from ingestion.prompts.registry import PromptRegistry


@dataclass
class SuiteResult:
    name: str
    metrics: dict[str, float]
    errors: list[dict[str, str]]
    case_count: int


async def eval_context(
    store: InMemoryOperationStore, operation: OperationType, case_id: str, data: dict[str, Any]
) -> OperationContext:
    request = OperationRequest.model_validate(
        {
            "schema_version": SCHEMA_VERSION,
            "request_id": str(uuid5(NAMESPACE_URL, case_id)),
            "operation_type": operation,
            "brand_id": str(uuid5(NAMESPACE_URL, "eval-brand")),
            "snapshot_id": str(uuid5(NAMESPACE_URL, "eval-snapshot")),
            "input_hash": "sha256:"
            + sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "depends_on": [
                {
                    "record_type": "source_revision",
                    "record_id": str(uuid5(NAMESPACE_URL, "eval-source")),
                    "revision": 1,
                }
            ],
            "input": data,
        }
    )
    record, _ = await store.create(request)
    await store.claim_next()
    return OperationContext(
        record.operation_id,
        request.request_id.root,
        request.brand_id.root,
        request.snapshot_id.root,
        request.input_hash.root,
        store,
    )


async def run_suite(
    name: str, cases: list[EvalCase], model: ModelPort | None, prompts: PromptRegistry
) -> SuiteResult:
    factories = {
        "injection": (OperationType.ingestion_screen_passages, make_screen_handler),
        "classify": (OperationType.ingestion_classify_source, make_classify_handler),
        "extract": (OperationType.ingestion_extract_evidence, make_extract_handler),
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
        ctx = await eval_context(store, operation, case.id, case.input)
        try:
            output = await factory(case_model, prompts)(ctx, case.input)
            outputs.append(output.output)
        except OperationFailure as exc:
            outputs.append(None)
            errors.append({"id": case.id, "code": exc.code.name})
        except ModelError:
            # A network or provider failure after the adapter's own retries: count it for this
            # case and keep going, so one bad call does not discard the whole run.
            outputs.append(None)
            errors.append({"id": case.id, "code": "MODEL_ERROR"})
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
