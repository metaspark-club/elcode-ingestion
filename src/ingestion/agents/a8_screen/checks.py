"""Verify screening coverage and quote grounding."""

from collections import Counter

from ingestion.contracts.understanding import LabelledPassage, ScreenPassagesOutput


def check_screen(passages: list[LabelledPassage], output: ScreenPassagesOutput) -> list[str]:
    """Require exactly one answer per unique label and ground all returned quotes."""
    errors: list[str] = []
    texts = {passage.label: passage.text for passage in passages}
    input_counts = Counter(passage.label for passage in passages)
    counts = Counter(item.passage for item in output.results)
    if any(count != 1 for count in input_counts.values()):
        errors.append("Input passage labels must be unique.")
    for label in input_counts:
        if counts[label] != 1:
            errors.append(f"Expected exactly one result for {label}.")
    for item in output.results:
        if item.passage not in texts:
            errors.append(f"Unknown passage label {item.passage}.")
        elif item.quote is not None and item.quote not in texts[item.passage]:
            errors.append(f"Quote for {item.passage} is not an exact substring.")
    return errors
