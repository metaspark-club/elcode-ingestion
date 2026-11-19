"""Handler for generate_questions (A5)."""

from typing import Any

from pydantic import ValidationError

from ingestion.agents.a5_questions.checks import check_questions
from ingestion.agents.runner import run_structured
from ingestion.contracts.brandwide import GenerateQuestionsInput, GenerateQuestionsOutput
from ingestion.contracts.envelope import SCHEMA_VERSION, ErrorCode, OperationType, Provenance
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationHandler
from ingestion.ports.model import ModelPort, ModelRequest, ModelResponse
from ingestion.prompts.registry import PromptRegistry
from ingestion.prompts.render import render_messages


class _CancellableModel:
    """Check cancellation before both the initial call and any repair call."""

    def __init__(self, model: ModelPort, ctx: OperationContext) -> None:
        self.model = model
        self.ctx = ctx

    async def complete(self, request: ModelRequest) -> ModelResponse:
        await self.ctx.raise_if_cancelled()
        return await self.model.complete(request)


def make_questions_handler(model: ModelPort, prompts: PromptRegistry) -> OperationHandler:
    """Create a question generation handler using the supplied model and prompts."""

    async def handler(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            inputs = GenerateQuestionsInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_INPUT, "invalid input") from exc
        sections = [
            f"Brand summary:\n{inputs.brand_summary}",
            "Gaps:\n"
            + "\n".join(
                f"{gap.rank} | {gap.field_key} | {gap.why_it_matters} | {gap.known_context}"
                for gap in sorted(inputs.gaps, key=lambda gap: gap.rank)
            ),
        ]
        if inputs.conflicts:
            sections.append(
                "Conflicts:\n"
                + "\n".join(
                    f"{conflict.topic} | {conflict.explanation} | {conflict.suggested_question}"
                    for conflict in inputs.conflicts
                )
            )
        if inputs.already_asked:
            sections.append("Already asked:\n" + "\n".join(f"- {q}" for q in inputs.already_asked))
        prompt = prompts.get("ingest.question_generator@1.0.0")
        system, user = render_messages(prompt, {"source": "\n\n".join(sections)})
        result = await run_structured(
            _CancellableModel(model, ctx),
            ModelRequest(
                system=system, user=user, json_schema=GenerateQuestionsOutput.model_json_schema()
            ),
            GenerateQuestionsOutput,
            check=lambda output: check_questions(inputs, output),
        )
        return HandlerOutput(
            output=result.value.model_dump(mode="json"),
            provenance=Provenance(
                operation_type=OperationType.GENERATE_QUESTIONS,
                implementation=prompt.ref,
                model=result.model,
                model_version=result.model_version,
                schema_version=SCHEMA_VERSION,
                input_hash=ctx.input_hash,
            ),
        )

    return handler
