"""Handler for detect_conflicts (A4)."""

from functools import partial
from typing import Any

from pydantic import ValidationError

from ingestion.agents.a4_conflicts.checks import check_cluster
from ingestion.agents.runner import run_structured
from ingestion.contracts.brandwide import (
    ClusterConflicts,
    ClusterResult,
    DetectConflictsInput,
    DetectConflictsResult,
)
from ingestion.contracts.envelope import SCHEMA_VERSION, ErrorCode, OperationType, Provenance
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationHandler
from ingestion.ports.model import ModelPort, ModelRequest, ModelResponse
from ingestion.prompts.registry import PromptRegistry
from ingestion.prompts.render import render_messages


class _CancellableModel:
    """Check cancellation for every model call, including structured repair."""

    def __init__(self, model: ModelPort, ctx: OperationContext) -> None:
        self.model = model
        self.ctx = ctx

    async def complete(self, request: ModelRequest) -> ModelResponse:
        await self.ctx.raise_if_cancelled()
        return await self.model.complete(request)


def make_conflicts_handler(model: ModelPort, prompts: PromptRegistry) -> OperationHandler:
    """Create a cluster-by-cluster conflict detection handler."""

    async def handler(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            inputs = DetectConflictsInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_INPUT, "invalid input") from exc
        ids = [statement.id for cluster in inputs.clusters for statement in cluster.statements]
        if len(ids) != len(set(ids)):
            raise OperationFailure(ErrorCode.INVALID_INPUT, "invalid input")

        prompt = prompts.get("ingest.conflict_detector@1.1.0")
        results: list[ClusterResult] = []
        last_model = ""
        last_model_version = ""
        for cluster in inputs.clusters:
            await ctx.raise_if_cancelled()
            source = "\n".join(
                f"{s.id} | {s.text} | {s.source} | {s.date if s.date is not None else '-'}"
                for s in cluster.statements
            )
            system, user = render_messages(prompt, {"source": source})
            result = await run_structured(
                _CancellableModel(model, ctx),
                ModelRequest(
                    system=system, user=user, json_schema=ClusterConflicts.model_json_schema()
                ),
                ClusterConflicts,
                check=partial(check_cluster, cluster),
            )
            results.append(
                ClusterResult(
                    cluster_id=cluster.cluster_id,
                    conflicts=result.value.conflicts,
                    consistent=result.value.consistent,
                )
            )
            last_model, last_model_version = result.model, result.model_version
        return HandlerOutput(
            output=DetectConflictsResult(results=results).model_dump(mode="json"),
            provenance=Provenance(
                operation_type=OperationType.DETECT_CONFLICTS,
                implementation=prompt.ref,
                model=last_model,
                model_version=last_model_version,
                schema_version=SCHEMA_VERSION,
                input_hash=ctx.input_hash,
            ),
        )

    return handler
