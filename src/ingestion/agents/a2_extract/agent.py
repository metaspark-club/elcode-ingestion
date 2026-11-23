"""Handler for extract_evidence (A2)."""

from typing import Any

from pydantic import ValidationError

from ingestion.agents.a2_extract.checks import ExtractEvidenceReply, check_extraction, verify_quotes
from ingestion.agents.catalogue import Catalogue, load_catalogue
from ingestion.agents.runner import run_structured
from ingestion.contracts.envelope import SCHEMA_VERSION, ErrorCode, OperationType, Provenance
from ingestion.contracts.understanding import (
    ExtractEvidenceInput,
    ExtractEvidenceOutput,
    ExtractEvidenceResult,
)
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationHandler
from ingestion.ports.model import ModelPort, ModelRequest
from ingestion.prompts.registry import PromptRegistry
from ingestion.prompts.render import render_messages


def make_extract_handler(
    model: ModelPort, prompts: PromptRegistry, catalogue: Catalogue | None = None
) -> OperationHandler:
    """Create an extraction handler using the supplied model and prompt registry."""
    fields = catalogue if catalogue is not None else load_catalogue()

    async def handler(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            inputs = ExtractEvidenceInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_INPUT, "invalid input") from exc
        await ctx.raise_if_cancelled()
        source = "\n\n".join(
            f"[{p.label}{' | ' + p.locator if p.locator else ''}] {p.text}" for p in inputs.passages
        )
        prompt = prompts.get("ingest.doc_extractor@1.1.0")
        system, user = render_messages(
            prompt,
            {"field_catalogue": fields.lines(inputs.section_hints or None), "source": source},
        )
        result = await run_structured(
            model,
            ModelRequest(
                system=system, user=user, json_schema=ExtractEvidenceOutput.model_json_schema()
            ),
            ExtractEvidenceReply,
            check=lambda output: check_extraction(inputs.passages, output, fields),
        )
        kept, dropped = verify_quotes(inputs.passages, result.value)
        dropped += result.value.dropped_prices
        return HandlerOutput(
            output=ExtractEvidenceResult(items=kept, dropped_items=dropped).model_dump(mode="json"),
            provenance=Provenance(
                operation_type=OperationType.EXTRACT_EVIDENCE,
                implementation=prompt.ref,
                model=result.model,
                model_version=result.model_version,
                schema_version=SCHEMA_VERSION,
                input_hash=ctx.input_hash,
            ),
        )

    return handler
