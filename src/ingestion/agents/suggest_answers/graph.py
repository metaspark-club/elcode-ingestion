"""Bounded LangGraph workflow for evidence-grounded answer suggestions."""

import re
from typing import Literal, TypedDict

from elcode_contracts.models import ProvenanceCall
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from ingestion.agents.runner import StructuredResult, run_structured
from ingestion.agents.suggest_answers.checks import select_evidence, verify_suggestions
from ingestion.contracts.brandwide import (
    EvidenceIn,
    SuggestAnswersInput,
    SuggestAnswersOutput,
    SuggestAnswersResult,
)
from ingestion.operations.context import OperationContext
from ingestion.ports.model import ModelPort, ModelRequest, ModelResponse
from ingestion.prompts.registry import Prompt
from ingestion.prompts.render import render_messages


class SuggestState(TypedDict):
    inputs: SuggestAnswersInput
    selected: list[EvidenceIn]
    draft: StructuredResult[SuggestAnswersOutput]
    errors: list[str]
    attempts: int
    calls: list[ProvenanceCall]
    result: SuggestAnswersResult


class _CancellableModel:
    def __init__(self, model: ModelPort, ctx: OperationContext) -> None:
        self.model = model
        self.ctx = ctx

    async def complete(self, request: ModelRequest) -> ModelResponse:
        await self.ctx.raise_if_cancelled()
        return await self.model.complete(request)


def make_graph(
    model: ModelPort, prompt: Prompt, ctx: OperationContext
) -> CompiledStateGraph[SuggestState, None, SuggestState, SuggestState]:
    """Compile a per-invocation workflow, including cancellation on schema repair calls."""

    def select(state: SuggestState) -> dict[str, object]:
        return {"selected": select_evidence(state["inputs"].questions, state["inputs"].evidence)}

    async def draft(state: SuggestState) -> dict[str, object]:
        await ctx.raise_if_cancelled()
        questions = [
            f"{q.field_key.root} | {q.answer_type} | {q.question} | {', '.join(q.options or [])}"
            for q in state["inputs"].questions
        ]
        evidence = [f"{e.id} | {e.source} | {e.text}" for e in state["selected"]]
        source = "Questions:\n" + "\n".join(questions) + "\nEvidence:\n" + "\n".join(evidence)
        source += "\nKnown gaps (Decide later):\n" + "\n".join(
            key.root for key in (state["inputs"].known_gaps or [])
        )
        system, user = render_messages(prompt, {"source": source})
        if state["errors"]:
            errors = "\n".join(state["errors"])
            errors = re.sub(r"<(?=/?untrusted_)", "&lt;", errors, flags=re.IGNORECASE)
            user += "\nPrevious errors:\n" + errors
        result = await run_structured(
            _CancellableModel(model, ctx),
            ModelRequest(
                system=system, user=user, json_schema=SuggestAnswersOutput.model_json_schema()
            ),
            SuggestAnswersOutput,
        )
        return {
            "draft": result,
            "attempts": state["attempts"] + 1,
            "calls": [*state.get("calls", []), result.call("suggest_answers", prompt.ref)],
        }

    def verify(state: SuggestState) -> dict[str, object]:
        return {
            "errors": verify_suggestions(
                state["inputs"].questions,
                {e.id: e for e in state["selected"]},
                state["draft"].value,
            )
        }

    def route(state: SuggestState) -> Literal["draft", "finalize"]:
        return "draft" if state["errors"] and state["attempts"] < 2 else "finalize"

    def finalize(state: SuggestState) -> dict[str, object]:
        output = state["draft"].value
        evidence = {e.id: e for e in state["selected"]}
        kept = []
        known_gaps = state["inputs"].known_gaps or []
        question_keys = {question.field_key.root for question in state["inputs"].questions}
        unanswerable = {key.root: key for key in output.unanswerable if key.root in question_keys}
        unanswerable.update({key.root: key for key in known_gaps})
        for suggestion in output.suggestions:
            single = SuggestAnswersOutput(
                suggestions=[suggestion], unanswerable=output.unanswerable
            )
            if verify_suggestions(state["inputs"].questions, evidence, single):
                if suggestion.field_key.root in question_keys:
                    unanswerable.setdefault(suggestion.field_key.root, suggestion.field_key)
            else:
                kept.append(suggestion)
        # A dropped duplicate field must not leave a kept suggestion in unanswerable.
        kept = [item for item in kept if item.field_key.root not in unanswerable]
        dropped = len(output.suggestions) - len(kept)
        return {
            "result": SuggestAnswersResult(
                suggestions=kept,
                unanswerable=list(unanswerable.values()),
                dropped_suggestions=dropped,
            )
        }

    graph = StateGraph(SuggestState)
    graph.add_node("select", select)
    graph.add_node("draft", draft)
    graph.add_node("verify", verify)
    graph.add_node("finalize", finalize)
    graph.add_edge(START, "select")
    graph.add_edge("select", "draft")
    graph.add_edge("draft", "verify")
    graph.add_conditional_edges("verify", route)
    graph.add_edge("finalize", END)
    return graph.compile()
