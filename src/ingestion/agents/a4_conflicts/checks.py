"""Semantic validation of cluster-scoped conflict results."""

from ingestion.contracts.brandwide import Cluster, ClusterConflicts


def check_cluster(cluster: Cluster, output: ClusterConflicts) -> list[str]:
    """Require valid, fully covered and mutually exclusive statement IDs."""
    allowed = {statement.id for statement in cluster.statements}
    conflicting: set[str] = set()
    errors: list[str] = []
    for conflict in output.conflicts:
        ids = set(conflict.ids)
        if len(ids) != len(conflict.ids) or len(ids) < 2:
            errors.append("Conflict must contain at least two distinct IDs without duplicates.")
        if not ids <= allowed:
            errors.append("Conflict contains an ID outside the cluster.")
        if len(conflict.explanation.split()) > 30:
            errors.append("Conflict explanation exceeds 30 words.")
        conflicting.update(ids)
    consistent = set(output.consistent)
    if not consistent <= allowed:
        errors.append("Consistent list contains an ID outside the cluster.")
    if conflicting & consistent:
        errors.append("An ID occurs in both a conflict and the consistent list.")
    if not allowed <= conflicting | consistent:
        errors.append("A cluster statement ID is missing from the output.")
    return errors
