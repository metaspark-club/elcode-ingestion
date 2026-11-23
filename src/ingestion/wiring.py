"""Construct operation handlers and their configured adapters."""

import importlib.util
from pathlib import Path

import ingestion.prompts
from ingestion.adapters.real.embedding_http import HttpEmbedding
from ingestion.adapters.real.http_files import HttpFilePort
from ingestion.adapters.real.openai_compat import OpenAICompatModel
from ingestion.agents.a1_classify.agent import make_classify_handler
from ingestion.agents.a2_extract.agent import make_extract_handler
from ingestion.agents.a3_describe.agent import make_describe_handler
from ingestion.agents.a4_conflicts.agent import make_conflicts_handler
from ingestion.agents.a5_questions.agent import make_questions_handler
from ingestion.agents.a8_screen.agent import make_screen_handler
from ingestion.agents.analyse_answers.agent import make_analyse_handler
from ingestion.agents.suggest_answers.agent import make_suggest_handler
from ingestion.contracts.envelope import OperationType
from ingestion.operations.embed_texts import make_embed_texts_handler
from ingestion.operations.parse_document import make_parse_document_handler
from ingestion.operations.registry import OperationRegistry
from ingestion.parsing.docling_parser import DoclingParser
from ingestion.parsing.passages import ParseLimits
from ingestion.parsing.text_parser import TextParser
from ingestion.ports.embedding import EmbeddingPort
from ingestion.ports.files import FilePort
from ingestion.ports.model import ModelPort, VisionModelPort
from ingestion.ports.parser import DocumentParser
from ingestion.prompts.registry import PromptRegistry
from ingestion.settings import Settings


def build_registry(
    *,
    model: ModelPort,
    vision: VisionModelPort,
    embedder: EmbeddingPort | None,
    files: FilePort,
    prompts: PromptRegistry,
    settings: Settings,
) -> OperationRegistry:
    parsers: list[DocumentParser] = [TextParser()]
    if importlib.util.find_spec("docling") is not None:
        parsers.append(DoclingParser())
    limits = ParseLimits(settings.max_pages, settings.max_passages, settings.max_passage_words)
    registry = OperationRegistry()
    registry.register(
        OperationType.ingestion_parse_document,
        make_parse_document_handler(files, parsers, limits, settings.max_file_bytes),
    )
    registry.register(OperationType.ingestion_screen_passages, make_screen_handler(model, prompts))
    registry.register(
        OperationType.ingestion_classify_source, make_classify_handler(model, prompts)
    )
    registry.register(
        OperationType.ingestion_extract_evidence, make_extract_handler(model, prompts)
    )
    registry.register(
        OperationType.ingestion_describe_photo,
        make_describe_handler(vision, files, prompts, max_image_bytes=settings.max_file_bytes),
    )
    if embedder is not None:
        registry.register(
            OperationType.ingestion_embed_texts,
            make_embed_texts_handler(embedder, expected_dimensions=settings.embedding_dimensions),
        )
    registry.register(
        OperationType.ingestion_detect_conflicts, make_conflicts_handler(model, prompts)
    )
    registry.register(
        OperationType.ingestion_generate_questions, make_questions_handler(model, prompts)
    )
    registry.register(OperationType.ingestion_analyse_answers, make_analyse_handler(model, prompts))
    registry.register(OperationType.ingestion_suggest_answers, make_suggest_handler(model, prompts))
    return registry


def build_default_registry(settings: Settings) -> OperationRegistry | None:
    if not settings.model_base_url:
        return None
    model = OpenAICompatModel(
        base_url=settings.model_base_url,
        model=settings.model_name,
        model_version=settings.model_version,
        api_key=settings.model_api_key.get_secret_value() if settings.model_api_key else None,
        timeout=settings.model_timeout_seconds,
        json_mode=settings.model_json_mode,
    )
    embedder = (
        HttpEmbedding(
            base_url=settings.embedding_base_url,
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
            model_version=settings.embedding_model_version,
            api_key=settings.embedding_api_key.get_secret_value()
            if settings.embedding_api_key
            else None,
        )
        if settings.embedding_base_url
        else None
    )
    files = HttpFilePort(
        settings.file_allowed_hosts,
        allow_http=settings.file_allow_http,
        timeout=settings.file_timeout_seconds,
    )
    assert ingestion.prompts.__file__ is not None
    prompts = PromptRegistry(Path(ingestion.prompts.__file__).parent)
    return build_registry(
        model=model,
        vision=model,
        embedder=embedder,
        files=files,
        prompts=prompts,
        settings=settings,
    )
