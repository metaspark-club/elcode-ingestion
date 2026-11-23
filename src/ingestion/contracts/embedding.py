"""Contract models for embedding text."""

from elcode_contracts.models import (
    IngestionEmbedTextsInput as EmbedTextsInput,
)
from elcode_contracts.models import (
    IngestionEmbedTextsItem as EmbedItem,
)
from elcode_contracts.models import (
    IngestionEmbedTextsOutput as EmbedTextsOutput,
)
from elcode_contracts.models import (
    IngestionEmbedTextsResult as EmbeddedItem,
)
from elcode_contracts.models import (
    Type8 as EmbedItemType,
)

__all__ = ["EmbedItem", "EmbedItemType", "EmbedTextsInput", "EmbedTextsOutput", "EmbeddedItem"]
