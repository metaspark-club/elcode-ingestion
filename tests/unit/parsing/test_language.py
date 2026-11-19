"""Decision #14: language detection must resist names and identifiers."""

import pytest

from ingestion.parsing.language import detect_language


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("We run football camps for children and our coaches teach the rules of the game.", "en"),
        (
            "We run football camps for children and our coaches teach the rules of the game. "
            "Our founder says: «Nous sommes la famille».",
            "en",
        ),
        ("Nuestro campamento de fútbol enseña a los niños a jugar con cuidado.", "other"),
        (
            "Nous sommes une entreprise familiale et nous aimons "
            "le football pour tous les enfants.",
            "other",
        ),
        ("Wir sind ein Verein und wir bieten Fußball für alle Kinder an.", "other"),
        ("Мы организуем футбольные лагеря для детей", "other"),
        ("EL OS Sports", "en"),
        ("Readable text fe33828e-0b25-4d56-aa67-b52f0e99f9e1 123", "en"),
        ("", "other"),
    ],
)
def test_detect_language(text: str, expected: str) -> None:
    assert detect_language(text) == expected
