"""Parsing limits and locators protect the parse_document contract."""

import pytest

from ingestion.contracts.envelope import ErrorCode
from ingestion.operations.failure import OperationFailure
from ingestion.parsing.passages import ParseLimits
from ingestion.parsing.text import parse_text


@pytest.mark.parametrize(
    ("data", "scenario"),
    [
        (b"# Title\n## Sub\nFirst paragraph.\n\nSecond paragraph.", "headings"),
        (b"#A\n##B\n#C\nParagraph.", "reset"),
        ((" ".join(["word"] * 1300)).encode(), "long"),
        (b"First.\n\nSecond.\n\nThird.", "limit"),
        (b"\xff", "invalid"),
        (b"", "empty"),
        (b" \n\t ", "empty"),
        (
            "Nuestro campamento de fútbol enseña a los niños a jugar con cuidado.".encode(),
            "spanish",
        ),
    ],
)
def test_text_parser(data: bytes, scenario: str) -> None:
    errors = {
        "limit": ErrorCode.FILE_TOO_LARGE,
        "invalid": ErrorCode.FILE_UNREADABLE,
        "empty": ErrorCode.NO_TEXT_LAYER,
    }
    if scenario in errors:
        with pytest.raises(OperationFailure) as exc:
            parse_text(data, ParseLimits(max_passages=2))
        assert exc.value.code == errors[scenario]
        assert not exc.value.retryable
        return

    result = parse_text(data)
    assert result.parser == "parser.text@1.1.0"
    assert result.page_count is None
    if scenario == "headings":
        assert [p.ordinal for p in result.passages] == [1, 2]
        assert [p.locator.paragraph for p in result.passages] == [1, 2]
        assert all(p.locator.heading_path == ["Title", "Sub"] for p in result.passages)
    elif scenario == "reset":
        assert result.passages[0].locator.heading_path == ["C"]
    elif scenario == "long":
        assert all(len(p.text.split()) <= 600 for p in result.passages)
        assert " ".join(p.text for p in result.passages).split() == data.decode().split()
    elif scenario == "spanish":
        assert result.language == "other"
