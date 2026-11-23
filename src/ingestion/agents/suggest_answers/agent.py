"""Handler for evidence-grounded draft answer suggestions."""

from typing import Any, cast

from pydantic import ValidationError

from ingestion.agents.suggest_answers.graph import SuggestState, make_graph
from ingestion.contracts.brandwide import SuggestAnswersInput
from ingestion.contracts.envelope import ErrorCode
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.provenance import model_provenance
from ingestion.operations.registry import OperationHandler
from ingestion.ports.model import ModelPort
from ingestion.prompts.registry import PromptRegistry


def make_suggest_handler(model: ModelPort, prompts: PromptRegistry) -> OperationHandler:
    """Create a handler with a bounded drafting and verification graph."""

    async def handler(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            inputs = SuggestAnswersInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_REQUEST, "invalid input") from exc
        await ctx.set_stage("extracting", 0)
        await ctx.raise_if_cancelled()
        prompt = prompts.get("ingest.answer_suggester@1.1.0")
        graph = make_graph(model, prompt, ctx)
        initial = cast(SuggestState, {"inputs": inputs, "errors": [], "attempts": 0})
        result = await graph.ainvoke(initial)
        return HandlerOutput(
            output=result["result"].model_dump(mode="json"),
            provenance=model_provenance(result["calls"]),
        )

    return handler
