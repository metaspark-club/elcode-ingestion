"""Build and embed application-provided text without storing it."""

from typing import Any

from pydantic import ValidationError

from ingestion.agents.embedding_text import build_embedding_text
from ingestion.contracts.embedding import EmbeddedItem, EmbedTextsInput, EmbedTextsOutput
from ingestion.contracts.envelope import SCHEMA_VERSION, ErrorCode, OperationType, Provenance
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationHandler
from ingestion.ports.embedding import EmbeddingPort

TEMPLATE_VERSION = "1.0.0"


def make_embed_texts_handler(
    embedder: EmbeddingPort, expected_dimensions: int = 1024, batch_size: int = 32
) -> OperationHandler:
    if batch_size < 1:
        raise ValueError("batch_size must be positive")

    async def handle(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            request = EmbedTextsInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_INPUT, "invalid input") from exc
        ids = [item.item_id for item in request.items]
        if len(set(ids)) != len(ids):
            raise OperationFailure(ErrorCode.INVALID_INPUT, "duplicate item_id")
        texts = [build_embedding_text(item) for item in request.items]
        vectors: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            await ctx.raise_if_cancelled()
            batch = texts[start : start + batch_size]
            result = await embedder.embed(batch)
            if (
                embedder.dimensions != expected_dimensions
                or len(result) != len(batch)
                or any(
                    len(vector) != expected_dimensions
                    or any(not isinstance(value, (int, float)) for value in vector)
                    for vector in result
                )
            ):
                raise OperationFailure(ErrorCode.INTERNAL, "embedding dimension mismatch")
            vectors.extend(result)
        output = EmbedTextsOutput(
            dimensions=expected_dimensions,
            results=[
                EmbeddedItem(item_id=item_id, text=text, vector=vector)
                for item_id, text, vector in zip(ids, texts, vectors, strict=True)
            ],
        )
        return HandlerOutput(
            output=output.model_dump(mode="json"),
            provenance=Provenance(
                operation_type=OperationType.EMBED_TEXTS,
                implementation=f"embedding.templates@{TEMPLATE_VERSION}",
                model=embedder.model,
                model_version=embedder.model_version,
                schema_version=SCHEMA_VERSION,
                input_hash=ctx.input_hash,
            ),
        )

    return handle
