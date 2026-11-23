"""Build and embed application-provided text without storing it."""

from math import isfinite
from typing import Any

from elcode_contracts.models import ProvenanceCall
from pydantic import ValidationError

from ingestion.agents.embedding_text import build_embedding_text
from ingestion.contracts.embedding import EmbeddedItem, EmbedTextsInput, EmbedTextsOutput
from ingestion.contracts.envelope import ErrorCode
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.provenance import PIPELINE_VERSION, model_provenance
from ingestion.operations.registry import OperationHandler
from ingestion.ports.embedding import EmbeddingPort


def make_embed_texts_handler(
    embedder: EmbeddingPort, expected_dimensions: int = 1024, batch_size: int = 32
) -> OperationHandler:
    if batch_size < 1:
        raise ValueError("batch_size must be positive")

    async def handle(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        try:
            request = EmbedTextsInput.model_validate(data)
        except ValidationError as exc:
            raise OperationFailure(ErrorCode.INVALID_REQUEST, "invalid input") from exc
        if expected_dimensions != 1024 or embedder.dimensions != 1024:
            raise OperationFailure(ErrorCode.INTERNAL, "embedding dimension mismatch")
        ids = [item.item_id for item in request.items]
        if len(set(ids)) != len(ids):
            raise OperationFailure(ErrorCode.INVALID_REQUEST, "duplicate item_id")
        texts = [build_embedding_text(item) for item in request.items]
        await ctx.set_stage("embedding", 0)
        vectors: list[list[float]] = []
        calls: list[ProvenanceCall] = []
        for start in range(0, len(texts), batch_size):
            await ctx.raise_if_cancelled()
            batch = texts[start : start + batch_size]
            result = await embedder.embed(batch)
            if len(result) != len(batch) or any(
                len(vector) != 1024
                or any(type(value) not in {int, float} or not isfinite(value) for value in vector)
                for vector in result
            ):
                raise OperationFailure(ErrorCode.INTERNAL, "embedding dimension mismatch")
            vectors.extend(result)
            calls.append(
                ProvenanceCall(
                    node="embed_texts",
                    prompt=None,
                    model=f"{embedder.model}@{embedder.model_version}",
                    output_schema=None,
                    attempts=1,
                )
            )
            await ctx.set_stage("embedding", len(vectors) * 100 // len(texts))
        output = EmbedTextsOutput(
            dimensions=1024,
            results=[
                EmbeddedItem(item_id=item_id, text=text, vector=vector)
                for item_id, text, vector in zip(ids, texts, vectors, strict=True)
            ],
        )
        return HandlerOutput(
            output=output.model_dump(mode="json"),
            provenance=model_provenance(
                calls, pipeline_version=f"{PIPELINE_VERSION}+embedding.templates.1.1.0"
            ),
        )

    return handle
