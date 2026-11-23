"""Build shared provenance for a pipeline run."""

from importlib.metadata import version

from elcode_contracts.models import Provenance, ProvenanceCall

PIPELINE_VERSION = version("elcode-ingestion")


def model_provenance(
    calls: list[ProvenanceCall], *, pipeline_version: str = PIPELINE_VERSION
) -> Provenance:
    last = calls[-1]
    return Provenance.model_validate(
        {
            "prompt_version": last.prompt,
            "model": last.model,
            "pipeline_version": pipeline_version,
            "calls": calls,
        }
    )
