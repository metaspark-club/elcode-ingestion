"""Shared brand-wide contracts and the intermediate replies requested from models."""

from elcode_contracts.models import (
    IngestionAnalyseAnswersAnswer as AnswerIn,
)
from elcode_contracts.models import (
    IngestionAnalyseAnswersClaim as AnswerClaim,
)
from elcode_contracts.models import (
    IngestionAnalyseAnswersGap as AnswerGap,
)
from elcode_contracts.models import (
    IngestionAnalyseAnswersInput as AnalyseAnswersInput,
)
from elcode_contracts.models import (
    IngestionAnalyseAnswersOutput as AnalyseAnswersResult,
)
from elcode_contracts.models import (
    IngestionAnalyseAnswersStatement as AnswerStatement,
)
from elcode_contracts.models import (
    IngestionDetectConflictsCluster as Cluster,
)
from elcode_contracts.models import (
    IngestionDetectConflictsClusterResult as ClusterResult,
)
from elcode_contracts.models import (
    IngestionDetectConflictsConflict as Conflict,
)
from elcode_contracts.models import (
    IngestionDetectConflictsInput as DetectConflictsInput,
)
from elcode_contracts.models import (
    IngestionDetectConflictsOutput as DetectConflictsResult,
)
from elcode_contracts.models import (
    IngestionFieldKey,
)
from elcode_contracts.models import (
    IngestionGenerateQuestionsInput as GenerateQuestionsInput,
)
from elcode_contracts.models import (
    IngestionGenerateQuestionsOutput as GenerateQuestionsOutput,
)
from elcode_contracts.models import (
    IngestionSuggestAnswersEvidence as EvidenceIn,
)
from elcode_contracts.models import (
    IngestionSuggestAnswersInput as SuggestAnswersInput,
)
from elcode_contracts.models import (
    IngestionSuggestAnswersOutput as SuggestAnswersResult,
)
from elcode_contracts.models import (
    IngestionSuggestAnswersQuestion as QuestionIn,
)
from elcode_contracts.models import (
    IngestionSuggestAnswersSuggestion as Suggestion,
)
from pydantic import BaseModel, ConfigDict

__all__ = [
    "AnalyseAnswersInput",
    "AnalyseAnswersOutput",
    "AnalyseAnswersResult",
    "AnswerIn",
    "Cluster",
    "ClusterConflicts",
    "ClusterResult",
    "DetectConflictsInput",
    "DetectConflictsResult",
    "EvidenceIn",
    "GenerateQuestionsInput",
    "GenerateQuestionsOutput",
    "QuestionIn",
    "SuggestAnswersInput",
    "SuggestAnswersOutput",
    "SuggestAnswersResult",
]


class ClusterConflicts(BaseModel):
    """The model compares one cluster at a time."""

    model_config = ConfigDict(extra="forbid")

    conflicts: list[Conflict]
    consistent: list[str]


class AnalyseAnswersOutput(BaseModel):
    """The model returns candidates; the service adds the dropped count."""

    model_config = ConfigDict(extra="forbid")

    statements: list[AnswerStatement]
    claims: list[AnswerClaim]
    gaps: list[AnswerGap]


class SuggestAnswersOutput(BaseModel):
    """The model drafts suggestions; the service adds the dropped count."""

    model_config = ConfigDict(extra="forbid")

    suggestions: list[Suggestion]
    unanswerable: list[IngestionFieldKey]
