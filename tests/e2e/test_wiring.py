"""Issue #85: operations are registered without contacting external services."""

from pathlib import Path

from pydantic import SecretStr

import ingestion.prompts
from ingestion.adapters.fakes.embedding import FakeEmbedding
from ingestion.adapters.fakes.files import InMemoryFiles
from ingestion.adapters.fakes.model import ScriptedModel, ScriptedVisionModel
from ingestion.contracts.envelope import INGESTION_OPERATION_TYPES, OperationType
from ingestion.main import create_app
from ingestion.prompts.registry import PromptRegistry
from ingestion.settings import Settings
from ingestion.wiring import build_registry


def test_registry_with_fakes() -> None:
    """Issue #85: every operation is available with supplied ports."""
    assert ingestion.prompts.__file__ is not None
    registry = build_registry(
        model=ScriptedModel([]),
        vision=ScriptedVisionModel([]),
        embedder=FakeEmbedding(),
        files=InMemoryFiles({}),
        prompts=PromptRegistry(Path(ingestion.prompts.__file__).parent),
        settings=Settings(),
    )
    assert registry.types() == INGESTION_OPERATION_TYPES


def test_default_registry() -> None:
    """Issue #85: configured app construction is offline; unconfigured stays empty."""
    configured = Settings(
        model_base_url="https://model.invalid",
        embedding_base_url="https://embedding.invalid",
        service_secret=SecretStr("secret"),
    )
    assert (
        create_app(configured, start_worker=False).state.registry.types()
        == INGESTION_OPERATION_TYPES
    )
    model_only = Settings(model_base_url="https://model.invalid", embedding_base_url=None)
    assert create_app(
        model_only, start_worker=False
    ).state.registry.types() == INGESTION_OPERATION_TYPES - {OperationType.ingestion_embed_texts}
    unconfigured = Settings(model_base_url=None, embedding_base_url=None)
    assert create_app(unconfigured, start_worker=False).state.registry.types() == set()
