"""Contract models for source screening, classification and evidence extraction."""

from elcode_contracts.models import (
    DocumentType,
)
from elcode_contracts.models import (
    IngestionClassifySourceInput as ClassifySourceInput,
)
from elcode_contracts.models import (
    IngestionClassifySourceOutput as ClassifySourceOutput,
)
from elcode_contracts.models import (
    IngestionExtractEvidenceInput as ExtractEvidenceInput,
)
from elcode_contracts.models import (
    IngestionExtractEvidenceItem as EvidenceItem,
)
from elcode_contracts.models import (
    IngestionExtractEvidenceOutput as ExtractEvidenceResult,
)
from elcode_contracts.models import (
    IngestionExtractEvidencePassage as ExtractPassage,
)
from elcode_contracts.models import (
    IngestionLabelledPassage as LabelledPassage,
)
from elcode_contracts.models import (
    IngestionScreenPassagesInput as ScreenPassagesInput,
)
from elcode_contracts.models import (
    IngestionScreenPassagesOutput as ScreenPassagesOutput,
)
from elcode_contracts.models import (
    SupportLevel2 as SupportLevel,
)
from elcode_contracts.models import (
    Type9 as EvidenceType,
)
from pydantic import BaseModel, ConfigDict

__all__ = [
    "ClassifySourceInput",
    "ClassifySourceOutput",
    "DocumentType",
    "EvidenceItem",
    "EvidenceType",
    "ExtractEvidenceInput",
    "ExtractEvidenceOutput",
    "ExtractEvidenceResult",
    "ExtractPassage",
    "LabelledPassage",
    "ScreenPassagesInput",
    "ScreenPassagesOutput",
    "SupportLevel",
]


class ExtractEvidenceOutput(BaseModel):
    """The extractor replies with items; the service adds the dropped count."""

    model_config = ConfigDict(extra="forbid")

    items: list[EvidenceItem]
