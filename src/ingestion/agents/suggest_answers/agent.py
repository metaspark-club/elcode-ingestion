"""Handler for evidence-grounded draft answer suggestions."""

from typing import Any, cast

from pydantic import ValidationError

from ingestion.agents.suggest_answers.graph import SuggestState, make_graph
from ingestion.contracts.brandwide import SuggestAnswersInput
from ingestion.contracts.envelope import SCHEMA_VERSION, ErrorCode, OperationType, Provenance
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationHandler
from ingestion.ports.model import ModelPort
from ingestion.prompts.registry import PromptRegistry


def make_suggest_handler(model: ModelPort, prompts: PromptRegistry) -> OperationHandler:
    """Create a handler with a bounded drafting and verification graph."""

    async def handler(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            inputs = SuggestAnswersInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_INPUT, "invalid input") from exc
        await ctx.raise_if_cancelled()
        prompt = prompts.get("ingest.answer_suggester@1.1.0")
        graph = make_graph(model, prompt, ctx)
        initial = cast(SuggestState, {"inputs": inputs, "errors": [], "attempts": 0})
        result = await graph.ainvoke(initial)
        return HandlerOutput(
            output=result["result"].model_dump(mode="json"),
            provenance=Provenance(
                operation_type=OperationType.SUGGEST_ANSWERS,
                implementation=prompt.ref,
                model=result["draft"].model,
                model_version=result["draft"].model_version,
                schema_version=SCHEMA_VERSION,
                input_hash=ctx.input_hash,
            ),
        )

    return handler
