"""Describe an image through the file and vision model ports."""

from typing import Any

from pydantic import ValidationError

from ingestion.agents.a3_describe.checks import check_description
from ingestion.agents.runner import run_structured
from ingestion.contracts.envelope import SCHEMA_VERSION, ErrorCode, OperationType, Provenance
from ingestion.contracts.photos import DescribePhotoInput, PhotoDescription
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationHandler
from ingestion.ports.errors import FileTooLargeError, FileUnreadableError
from ingestion.ports.files import FilePort
from ingestion.ports.model import (
    ModelPort,
    ModelRequest,
    ModelResponse,
    VisionModelPort,
    VisionRequest,
)
from ingestion.prompts.registry import PromptRegistry
from ingestion.prompts.render import render_messages


class VisionAsModel(ModelPort):
    def __init__(self, vision: VisionModelPort, image: bytes, media_type: str) -> None:
        self.vision = vision
        self.image = image
        self.media_type = media_type

    async def complete(self, request: ModelRequest) -> ModelResponse:
        return await self.vision.describe(
            VisionRequest(
                system=request.system,
                user=request.user,
                image=self.image,
                media_type=self.media_type,
                json_schema=request.json_schema,
            )
        )


def make_describe_handler(
    vision: VisionModelPort,
    files: FilePort,
    prompts: PromptRegistry,
    max_image_bytes: int = 10_000_000,
) -> OperationHandler:
    async def handler(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            inputs = DescribePhotoInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_INPUT, "invalid input") from exc
        await ctx.raise_if_cancelled()
        try:
            image = await files.read(inputs.file_ref, max_image_bytes)
        except FileTooLargeError as exc:
            raise OperationFailure(ErrorCode.FILE_TOO_LARGE, "File is too large") from exc
        except FileUnreadableError as exc:
            raise OperationFailure(ErrorCode.FILE_UNREADABLE, "File is unreadable") from exc
        if len(image) > max_image_bytes:
            raise OperationFailure(ErrorCode.FILE_TOO_LARGE, "File is too large")
        await ctx.raise_if_cancelled()

        lines: list[str] = []
        if inputs.file_name:
            lines.append(f"File name: {inputs.file_name}")
        if inputs.caption:
            lines.append(f"Caption: {inputs.caption}")
        vocabulary: list[str] = []
        if inputs.mood_words:
            vocabulary.append(f"moods: {', '.join(inputs.mood_words)}")
        if inputs.pillar_names:
            vocabulary.append(f"pillars: {', '.join(inputs.pillar_names)}")
        if vocabulary:
            lines.append(f"Vocabulary {' | '.join(vocabulary)}")
        prompt = prompts.get("ingest.photo_describer@1.0.0")
        system, user = render_messages(prompt, {"context": "\n".join(lines)})
        result = await run_structured(
            VisionAsModel(vision, image, inputs.media_type),
            ModelRequest(
                system=system, user=user, json_schema=PhotoDescription.model_json_schema()
            ),
            PhotoDescription,
            check=lambda output: check_description(output, inputs),
        )
        return HandlerOutput(
            output=result.value.model_dump(mode="json"),
            provenance=Provenance(
                operation_type=OperationType.DESCRIBE_PHOTO,
                implementation=prompt.ref,
                model=result.model,
                model_version=result.model_version,
                schema_version=SCHEMA_VERSION,
                input_hash=ctx.input_hash,
            ),
        )

    return handler
