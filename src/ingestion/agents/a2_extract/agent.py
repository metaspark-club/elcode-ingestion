"""Handler for extract_evidence (A2)."""

import logging
from typing import Any

from pydantic import ValidationError

from ingestion.agents.a2_extract.checks import (
    ExtractEvidenceReply,
    check_extraction,
    filter_redundant_evidence,
    verify_quotes,
)
from ingestion.agents.catalogue import Catalogue, load_catalogue
from ingestion.agents.runner import StructuredResult, run_structured
from ingestion.contracts.envelope import ErrorCode
from ingestion.contracts.understanding import (
    ExtractEvidenceInput,
    ExtractEvidenceOutput,
    ExtractEvidenceResult,
)
from ingestion.observability.logs import log_event
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.provenance import model_provenance
from ingestion.operations.registry import OperationHandler
from ingestion.ports.model import ModelPort, ModelRequest
from ingestion.prompts.registry import Prompt, PromptRegistry
from ingestion.prompts.render import render_messages

PROMPT_REF = "ingest.doc_extractor@1.3.0"
logger = logging.getLogger(__name__)


async def extract(
    inputs: ExtractEvidenceInput, model: ModelPort, prompt: Prompt, fields: Catalogue
) -> StructuredResult[ExtractEvidenceReply]:
    """Render and validate A2 with a specified prompt version."""
    source = "\n\n".join(
        f"[{p.label.root}{' | ' + p.locator if p.locator else ''}] {p.text}"
        for p in inputs.passages
    )
    system, user = render_messages(
        prompt,
        {"field_catalogue": fields.lines(inputs.section_hints or None), "source": source},
    )
    return await run_structured(
        model,
        ModelRequest(
            system=system, user=user, json_schema=ExtractEvidenceOutput.model_json_schema()
        ),
        ExtractEvidenceReply,
        check=lambda output: check_extraction(inputs.passages, output, fields),
    )


def make_extract_handler(
    model: ModelPort, prompts: PromptRegistry, catalogue: Catalogue | None = None
) -> OperationHandler:
    """Create an extraction handler using the supplied model and prompt registry."""
    fields = catalogue if catalogue is not None else load_catalogue()

    async def handler(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            inputs = ExtractEvidenceInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_REQUEST, "invalid input") from exc
        await ctx.set_stage("extracting", 0)
        await ctx.raise_if_cancelled()
        prompt = prompts.get(PROMPT_REF)
        result = await extract(inputs, model, prompt, fields)
        await ctx.set_stage("checking_quotes")
        kept, dropped = verify_quotes(inputs.passages, result.value)
        kept, metadata, duplicates = filter_redundant_evidence(kept)
        for reason, count in (("document_metadata", metadata), ("duplicate_statement", duplicates)):
            if count:
                log_event(
                    logger,
                    "extract_evidence_filtered",
                    operation_id=ctx.operation_id,
                    reason=reason,
                    dropped=count,
                )
        dropped += result.value.dropped_prices + metadata + duplicates
        return HandlerOutput(
            output=ExtractEvidenceResult(items=kept, dropped_items=dropped).model_dump(
                mode="json", exclude_none=True
            ),
            provenance=model_provenance([result.call("extract_evidence", prompt.ref, "2.0.0")]),
        )

    return handler
