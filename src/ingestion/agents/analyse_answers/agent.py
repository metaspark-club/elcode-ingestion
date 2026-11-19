"""Handler for analyse_answers."""

from typing import Any

from pydantic import ValidationError

from ingestion.agents.analyse_answers.checks import check_analysis, verify_quotes
from ingestion.agents.runner import run_structured
from ingestion.contracts.brandwide import (
    AnalyseAnswersInput,
    AnalyseAnswersOutput,
    AnalyseAnswersResult,
)
from ingestion.contracts.envelope import SCHEMA_VERSION, ErrorCode, OperationType, Provenance
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationHandler
from ingestion.ports.model import ModelPort, ModelRequest, ModelResponse
from ingestion.prompts.registry import PromptRegistry
from ingestion.prompts.render import render_messages


class _CancellableModel:
    def __init__(self, model: ModelPort, ctx: OperationContext) -> None:
        self.model = model
        self.ctx = ctx

    async def complete(self, request: ModelRequest) -> ModelResponse:
        await self.ctx.raise_if_cancelled()
        return await self.model.complete(request)


def make_analyse_handler(model: ModelPort, prompts: PromptRegistry) -> OperationHandler:
    """Create an answer analysis handler using the supplied model and prompts."""

    async def handler(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            inputs = AnalyseAnswersInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_INPUT, "invalid input") from exc
        ids = [answer.answer_id for answer in inputs.answers]
        if len(ids) != len(set(ids)):
            raise OperationFailure(ErrorCode.INVALID_INPUT, "invalid input")
        source = "\n\n".join(
            f"[{answer.answer_id} | {answer.field_key}] Question: {answer.question}\n"
            f"Answer: {answer.answer_text}"
            for answer in inputs.answers
        )
        prompt = prompts.get("ingest.answer_analyser@1.0.0")
        system, user = render_messages(prompt, {"source": source})
        result = await run_structured(
            _CancellableModel(model, ctx),
            ModelRequest(
                system=system, user=user, json_schema=AnalyseAnswersOutput.model_json_schema()
            ),
            AnalyseAnswersOutput,
            check=lambda output: check_analysis(inputs.answers, output),
        )
        kept, dropped = verify_quotes(inputs.answers, result.value)
        return HandlerOutput(
            output=AnalyseAnswersResult(
                statements=kept.statements,
                claims=kept.claims,
                gaps=kept.gaps,
                dropped_items=dropped,
            ).model_dump(mode="json"),
            provenance=Provenance(
                operation_type=OperationType.ANALYSE_ANSWERS,
                implementation=prompt.ref,
                model=result.model,
                model_version=result.model_version,
                schema_version=SCHEMA_VERSION,
                input_hash=ctx.input_hash,
            ),
        )

    return handler
