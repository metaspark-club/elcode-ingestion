"""Screen labelled passages for instruction-like text."""

from typing import Any

from pydantic import ValidationError

from ingestion.agents.a8_screen.checks import check_screen
from ingestion.agents.runner import run_structured
from ingestion.contracts.envelope import ErrorCode
from ingestion.contracts.understanding import ScreenPassagesInput, ScreenPassagesOutput
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.provenance import model_provenance
from ingestion.operations.registry import OperationHandler
from ingestion.ports.model import ModelPort, ModelRequest
from ingestion.prompts.registry import PromptRegistry
from ingestion.prompts.render import render_messages


def make_screen_handler(model: ModelPort, prompts: PromptRegistry) -> OperationHandler:
    async def handle(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            input_data = ScreenPassagesInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_REQUEST, "invalid input") from exc
        await ctx.set_stage("screening", 0)
        await ctx.raise_if_cancelled()
        source = "\n\n".join(f"[{p.label.root}] {p.text}" for p in input_data.passages)
        prompt = prompts.get("ingest.instruction_screen@1.0.0")
        system, user = render_messages(prompt, {"source": source})
        result = await run_structured(
            model,
            ModelRequest(
                system=system, user=user, json_schema=ScreenPassagesOutput.model_json_schema()
            ),
            ScreenPassagesOutput,
            check=lambda out: check_screen(input_data.passages, out),
        )
        return HandlerOutput(
            output=result.value.model_dump(mode="json"),
            provenance=model_provenance([result.call("screen_passages", prompt.ref)]),
        )

    return handle
