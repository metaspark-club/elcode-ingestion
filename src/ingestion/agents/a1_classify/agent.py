"""Classify source documents with bounded, untrusted input."""

from typing import Any

from pydantic import ValidationError

from ingestion.agents.a1_classify.checks import check_classification
from ingestion.agents.catalogue import Catalogue, load_catalogue
from ingestion.agents.runner import run_structured
from ingestion.contracts.envelope import SCHEMA_VERSION, ErrorCode, OperationType, Provenance
from ingestion.contracts.understanding import ClassifySourceInput, ClassifySourceOutput
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationHandler
from ingestion.ports.model import ModelPort, ModelRequest
from ingestion.prompts.registry import PromptRegistry
from ingestion.prompts.render import render_messages


def make_classify_handler(
    model: ModelPort, prompts: PromptRegistry, catalogue: Catalogue | None = None
) -> OperationHandler:
    catalogue = catalogue if catalogue is not None else load_catalogue()

    async def handler(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            source = ClassifySourceInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_INPUT, "invalid input") from exc
        await ctx.raise_if_cancelled()

        blocks: list[str] = []
        remaining = 6000
        for passage in source.passages:
            if remaining == 0:
                break
            text = passage.text[:remaining]
            blocks.append(f"[{passage.label}] {text}")
            remaining -= len(text)
        outline = "\n".join(source.outline)
        passage_text = "\n\n".join(blocks)
        source_text = (
            f"Upload slot: {source.upload_slot}\n"
            f"File name: {source.file_name}\n"
            f"Page count: {source.page_count}\n"
            f"Outline:\n{outline}\n"
            f"Passages:\n{passage_text}"
        )
        prompt = prompts.get("ingest.source_classifier@1.0.0")
        system, user = render_messages(
            prompt, {"source": source_text, "field_prefixes": ", ".join(catalogue.prefixes())}
        )
        result = await run_structured(
            model,
            ModelRequest(
                system=system, user=user, json_schema=ClassifySourceOutput.model_json_schema()
            ),
            ClassifySourceOutput,
            check=lambda output: check_classification(output, catalogue),
        )
        return HandlerOutput(
            output=result.value.model_dump(mode="json"),
            provenance=Provenance(
                operation_type=OperationType.CLASSIFY_SOURCE,
                implementation=prompt.ref,
                model=result.model,
                model_version=result.model_version,
                schema_version=SCHEMA_VERSION,
                input_hash=ctx.input_hash,
            ),
        )

    return handler
