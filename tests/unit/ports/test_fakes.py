"""Port fake scenarios specified by issue #36."""

import asyncio
import math

import pytest

from ingestion.adapters.fakes.embedding import FakeEmbedding
from ingestion.adapters.fakes.files import InMemoryFiles
from ingestion.adapters.fakes.model import ScriptedModel
from ingestion.ports.errors import FileTooLargeError, FileUnreadableError, ModelError
from ingestion.ports.model import ModelRequest


def test_scripted_model_order_and_calls() -> None:
    """Protect deterministic fakes (decision #10)."""
    fake = ScriptedModel(["first", "second"])
    requests = [ModelRequest(system="system", user=user) for user in ("one", "two")]

    async def run() -> None:
        responses = [await fake.complete(request) for request in requests]
        assert [response.text for response in responses] == ["first", "second"]
        assert all(response.model == "fake-model" for response in responses)
        assert all(response.model_version == "1" for response in responses)
        assert fake.calls == requests

    asyncio.run(run())


def test_scripted_model_error() -> None:
    """Protect the runner's retryable error path."""
    error = ModelError("temporary", retryable=True)
    fake = ScriptedModel([error])
    with pytest.raises(ModelError) as exc:
        asyncio.run(fake.complete(ModelRequest(system="", user="")))
    assert exc.value is error
    assert exc.value.retryable


def test_scripted_model_exhausted() -> None:
    """Protect tests against unexpected extra model calls."""
    fake = ScriptedModel([])
    with pytest.raises(AssertionError, match="ScriptedModel exhausted"):
        asyncio.run(fake.complete(ModelRequest(system="", user="")))


def test_fake_embedding() -> None:
    """Protect deterministic unit vectors of the configured size (decision #7)."""
    fake = FakeEmbedding(dimensions=16)
    texts = ["first", "first", "second"]
    vectors = asyncio.run(fake.embed(texts))
    assert vectors[0] == vectors[1]
    assert vectors[0] != vectors[2]
    assert all(len(vector) == 16 for vector in vectors)
    assert all(math.isclose(math.sqrt(sum(x * x for x in vector)), 1.0) for vector in vectors)
    assert fake.calls == [texts]


def test_in_memory_files() -> None:
    """Protect file availability and size limits."""
    fake = InMemoryFiles({"file": b"data"})
    assert asyncio.run(fake.read("file", 4)) == b"data"
    with pytest.raises(FileUnreadableError):
        asyncio.run(fake.read("missing", 4))
    with pytest.raises(FileTooLargeError):
        asyncio.run(fake.read("file", 3))
