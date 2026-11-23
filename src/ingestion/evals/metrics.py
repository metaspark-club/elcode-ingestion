"""Pure, micro-averaged scoring for evaluation cases."""

import re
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


# A currency amount, such as "$14", "80 EGP" or "1,500 EGP" (D-23: product prices are never facts).
_PRICE = re.compile(
    r"([$€£]\s?\d)|(\d[\d,.]*\s?(egp|usd|eur|le|pounds?|dollars?)\b)", re.IGNORECASE
)


def _overlap(phrase: str, haystack: str) -> float:
    words = re.findall(r"\w+", phrase)
    have = set(re.findall(r"\w+", haystack))
    return sum(w in have for w in words) / len(words) if words else 0.0


def extract_metrics(
    cases: list[tuple[Any, ...]],
) -> dict[str, float]:
    """Each case is (expected phrases, items, passages, dropped[, allowed phrases]).

    A phrase matches an item when it is a substring of the item's text or quote, or when at least
    70% of the phrase's words appear in them (so paraphrases count). Items that mention an allowed
    phrase (for example the brand name) and match no expected phrase are neutral: left out of
    precision, but still counted for quote validity.
    """
    correct = returned = matched = expected_count = valid = all_items = dropped = 0
    price_leaks = 0
    for case in cases:
        phrases, items, passages, case_dropped = case[:4]
        allowed = [a.casefold() for a in (case[4] if len(case) > 4 else [])]
        phrases = [phrase.casefold() for phrase in phrases]
        price_leaks += sum(
            bool(_PRICE.search(item["text"] + " " + item["quote"])) for item in items
        )
        all_items += len(items)
        valid += sum(item["quote"] in passages.get(item["passage"], "") for item in items)

        def hits(item: dict[str, Any], phrase_list: list[str]) -> bool:
            text, quote = item["text"].casefold(), item["quote"].casefold()
            return any(
                p in text or p in quote or _overlap(p, text + " " + quote) >= 0.7
                for p in phrase_list
            )

        scored = [i for i in items if hits(i, phrases) or not hits(i, allowed)]
        correct += sum(hits(i, phrases) for i in scored)
        returned += len(scored)
        matched += sum(any(hits(i, [p]) for i in items) for p in phrases)
        expected_count += len(phrases)
        dropped += case_dropped
    # No returned items means vacuous precision and quote validity; no expected
    # positives means recall is unmeasurable and conservatively scores zero.
    return {
        "precision": correct / returned if returned else 1.0,
        "recall": matched / expected_count if expected_count else 0.0,
        "quote_validity": valid / all_items if all_items else 1.0,
        "price_leak_rate": price_leaks / all_items if all_items else 0.0,
        "dropped_rate": dropped / (all_items + dropped) if all_items + dropped else 0.0,
    }
