"""Deterministic embedding text templates (decision #13)."""

from ingestion.contracts.embedding import EmbedItem, EmbedItemType
from ingestion.contracts.envelope import ErrorCode
from ingestion.operations.failure import OperationFailure


def build_embedding_text(item: EmbedItem, max_words: int = 1500) -> str:
    """Build the exact text to embed, capped at a word boundary."""

    def scalar(name: str, *, required: bool = False) -> str:
        value = item.fields.get(name, "")
        result = " ".join(value.split()) if isinstance(value, str) else ""
        if required and not result:
            raise OperationFailure(ErrorCode.INVALID_INPUT, f"missing field: {name}")
        return result

    def entries(name: str, separator: str = ", ") -> str:
        value = item.fields.get(name, [])
        if not isinstance(value, list):
            return ""
        normalized = (" ".join(entry.split()) for entry in value)
        return separator.join(entry for entry in normalized if entry)

    def optional(label: str, value: str, suffix: str = ".") -> str:
        return f" {label}: {value}{suffix}" if value else ""

    if item.type == EmbedItemType.PASSAGE:
        text = scalar("text", required=True)
        result = (
            "Document passage."
            + optional("Section", entries("heading_path", " > "))
            + optional("Source", scalar("document_type"))
            + f" {text}"
        )
    elif item.type == EmbedItemType.EVIDENCE:
        statement = scalar("statement", required=True)
        kind = scalar("kind")
        result = f"Evidence{f' ({kind})' if kind else ''}: {statement}" + optional(
            "Entities", entries("entities")
        )
    elif item.type == EmbedItemType.PHOTO_DESCRIPTION:
        description = scalar("description", required=True)
        result = (
            f"Photo: {description}"
            + optional("Subjects", entries("subjects"))
            + optional("Setting", scalar("setting"))
            + optional("Mood", scalar("mood"))
            + optional("Asset tags", entries("tags"))
        )
    elif item.type == EmbedItemType.ASSET_RECORD:
        name = scalar("name", required=True)
        kind = scalar("kind")
        result = (
            f"Asset: {name}{f' ({kind})' if kind else ''}."
            + optional("Tags", entries("tags"))
            + optional("Notes", scalar("notes"), "")
        )
    elif item.type == EmbedItemType.ANSWER:
        question = scalar("question", required=True)
        answer = scalar("answer", required=True)
        result = f"Question: {question} Answer: {answer}"
    else:
        statement = scalar("statement", required=True)
        field_key = scalar("field_key")
        result = f"Fact{f' ({field_key})' if field_key else ''}: {statement}"

    return " ".join(result.split()[: max(0, max_words)])
