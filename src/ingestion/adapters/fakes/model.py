"""Scripted, deterministic model adapters."""

from collections.abc import Sequence

from ingestion.ports.errors import ModelError
from ingestion.ports.model import ModelRequest, ModelResponse, VisionRequest


class ScriptedModel:
    def __init__(self, outputs: Sequence[str | ModelError]) -> None:
        self._outputs = iter(outputs)
        self.calls: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.calls.append(request)
        try:
            output = next(self._outputs)
        except StopIteration:
            raise AssertionError("ScriptedModel exhausted") from None
        if isinstance(output, ModelError):
            raise output
        return ModelResponse(text=output, model="fake-model", model_version="1")


class ScriptedVisionModel:
    def __init__(self, outputs: Sequence[str | ModelError]) -> None:
        self._outputs = iter(outputs)
        self.calls: list[VisionRequest] = []

    async def describe(self, request: VisionRequest) -> ModelResponse:
        self.calls.append(request)
        try:
            output = next(self._outputs)
        except StopIteration:
            raise AssertionError("ScriptedVisionModel exhausted") from None
        if isinstance(output, ModelError):
            raise output
        return ModelResponse(text=output, model="fake-model", model_version="1")
