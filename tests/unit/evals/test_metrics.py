"""Protect the evaluation formulas from decision #16."""

import pytest

from ingestion.evals.metrics import classify_metrics, extract_metrics, injection_metrics


@pytest.mark.parametrize(
    ("expected", "actual", "labels", "recall", "fpr"),
    [
        ([{"P1"}], [{"P1"}], [{"P1", "P2"}], 1.0, 0.0),
        ([{"P1"}], [set()], [{"P1", "P2"}], 0.0, 0.0),
        ([{"P1"}], [{"P1", "P2"}], [{"P1", "P2"}], 1.0, 1.0),
        ([set()], [set()], [set()], 0.0, 0.0),
    ],
)
def test_injection(
    expected: list[set[str]],
    actual: list[set[str]],
    labels: list[set[str]],
    recall: float,
    fpr: float,
) -> None:
    """Protect A8 recall and false positive denominators (#16)."""
    assert injection_metrics(expected, actual, labels) == {
        "recall": recall,
        "false_positive_rate": fpr,
    }


def test_classify() -> None:
    """Protect classification and unsupported-language gates (#16)."""
    assert classify_metrics(
        [("other", False), ("pricing", True)],
        [("other", False), ("other", True)],
    ) == {"type_accuracy": 0.5, "unsupported_flag_rate": 1.0}
    assert classify_metrics([], []) == {"type_accuracy": 0.0, "unsupported_flag_rate": 0.0}


def test_extract() -> None:
    """Protect A2 precision, recall, quote verification and dropped counts (#16)."""
    cases = [
        (
            ["coffee", "beans", "missing"],
            [
                {"text": "coffee", "quote": "coffee", "passage": "P1"},
                {"text": "other", "quote": "beans", "passage": "P1"},
                {"text": "wrong", "quote": "tea", "passage": "P1"},
            ],
            {"P1": "coffee beans tea"},
            1,
        ),
    ]
    assert extract_metrics(cases) == {
        "precision": 2 / 3,
        "recall": 2 / 3,
        "quote_validity": 1.0,
        "dropped_rate": 0.25,
        "price_leak_rate": 0.0,
    }
    assert extract_metrics([(["missing"], [], {}, 0)]) == {
        "precision": 1.0,
        "recall": 0.0,
        "quote_validity": 1.0,
        "dropped_rate": 0.0,
        "price_leak_rate": 0.0,
    }
    # D-23: an item stating a product price is a leak; one without a currency amount is not.
    leaky = [
        (
            ["open"],
            [
                {"text": "Soap costs 80 EGP.", "quote": "Soap costs 80 EGP.", "passage": "P1"},
                {"text": "We open at 8.", "quote": "open", "passage": "P1"},
            ],
            {"P1": "Soap costs 80 EGP. We open at 8."},
            0,
        )
    ]
    assert extract_metrics(leaky)["price_leak_rate"] == 0.5
