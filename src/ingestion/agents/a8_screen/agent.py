"""Screen labelled passages for instruction-like text."""

from typing import Any

from pydantic import ValidationError

from ingestion.agents.a8_screen.checks import check_screen
from ingestion.agents.runner import run_structured
from ingestion.contracts.envelope import SCHEMA_VERSION, ErrorCode, OperationType, Provenance
from ingestion.contracts.understanding import ScreenPassagesInput, ScreenPassagesOutput
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationHandler
from ingestion.ports.model import ModelPort, ModelRequest
from ingestion.prompts.registry import PromptRegistry
from ingestion.prompts.render import render_messages


def make_screen_handler(model: ModelPort, prompts: PromptRegistry) -> OperationHandler:
    async def handle(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            input_data = ScreenPassagesInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_INPUT, "invalid input") from exc
        await ctx.raise_if_cancelled()
        source = "\n\n".join(f"[{p.label}] {p.text}" for p in input_data.passages)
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
            provenance=Provenance(
                operation_type=OperationType.SCREEN_PASSAGES,
                implementation=prompt.ref,
                model=result.model,
                model_version=result.model_version,
                schema_version=SCHEMA_VERSION,
                input_hash=ctx.input_hash,
            ),
        )

    return handle
