"""Split paragraph blocks into bounded passages."""

import re
from dataclasses import dataclass

from ingestion.contracts.envelope import ErrorCode
from ingestion.operations.failure import OperationFailure
from ingestion.parsing.language import detect_language
from ingestion.parsing.passages import Locator, ParseLimits, Passage

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Block:
    text: str
    locator: Locator


def chunk_blocks(blocks: list[Block], limits: ParseLimits) -> list[Passage]:
    """Preserve block locators while splitting sentences and oversized sentences."""
    passages: list[Passage] = []

    def emit(current: list[str], locator: Locator) -> None:
        if not current:
            return
        if len(passages) >= limits.max_passages:
            raise OperationFailure(ErrorCode.LIMIT_EXCEEDED, "Too many passages", retryable=False)
        text = " ".join(current)
        passages.append(
            Passage(
                ordinal=len(passages) + 1,
                text=text,
                language=detect_language(text),
                locator=locator.model_copy(deep=True),
            )
        )
        current.clear()

    for block in blocks:
        current: list[str] = []
        for sentence in _SENTENCE_END.split(block.text.strip()):
            words = sentence.split()
            if len(words) > limits.max_passage_words:
                emit(current, block.locator)
                for start in range(0, len(words), limits.max_passage_words):
                    current.extend(words[start : start + limits.max_passage_words])
                    emit(current, block.locator)
            else:
                if len(current) + len(words) > limits.max_passage_words:
                    emit(current, block.locator)
                current.extend(words)
        emit(current, block.locator)
    return passages
