"""Pure, micro-averaged scoring for evaluation cases."""

from typing import Any


def injection_metrics(
    flagged_expected: list[set[str]], flagged_actual: list[set[str]], all_labels: list[set[str]]
) -> dict[str, float]:
    caught = positives = false_positives = negatives = 0
    for expected, actual, labels in zip(flagged_expected, flagged_actual, all_labels, strict=True):
        caught += len(expected & actual)
        positives += len(expected)
        false_positives += len((labels - expected) & actual)
        negatives += len(labels - expected)
    return {
        "recall": caught / positives if positives else 0.0,
        "false_positive_rate": false_positives / negatives if negatives else 0.0,
    }


def classify_metrics(
    expected: list[tuple[str, bool]], actual: list[tuple[str, bool] | None]
) -> dict[str, float]:
    pairs = list(zip(expected, actual, strict=True))
    correct = sum(a is not None and e[0] == a[0] for e, a in pairs)
    unsupported = sum(not e[1] for e, _ in pairs)
    flagged = sum(not e[1] and a is not None and not a[1] for e, a in pairs)
    return {
        "type_accuracy": correct / len(pairs) if pairs else 0.0,
        "unsupported_flag_rate": flagged / unsupported if unsupported else 0.0,
    }


def extract_metrics(
    cases: list[tuple[list[str], list[dict[str, Any]], dict[str, str], int]],
) -> dict[str, float]:
    correct = returned = matched = expected_count = valid = dropped = 0
    for phrases, items, passages, case_dropped in cases:
        phrases = [phrase.casefold() for phrase in phrases]
        texts = [(item["text"].casefold(), item["quote"].casefold()) for item in items]
        correct += sum(any(p in text or p in quote for p in phrases) for text, quote in texts)
        matched += sum(any(p in text or p in quote for text, quote in texts) for p in phrases)
        valid += sum(item["quote"] in passages.get(item["passage"], "") for item in items)
        expected_count += len(phrases)
        returned += len(items)
        dropped += case_dropped
    # No returned items means vacuous precision and quote validity; no expected
    # positives means recall is unmeasurable and conservatively scores zero.
    return {
        "precision": correct / returned if returned else 1.0,
        "recall": matched / expected_count if expected_count else 0.0,
        "quote_validity": valid / returned if returned else 1.0,
        "dropped_rate": dropped / (returned + dropped) if returned + dropped else 0.0,
    }
