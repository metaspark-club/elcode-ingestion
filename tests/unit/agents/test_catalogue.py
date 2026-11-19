import pytest

from ingestion.agents.catalogue import load_catalogue


@pytest.mark.parametrize(
    ("check", "value", "expected"),
    [
        ("key", "s5.claims.allowed[]", True),
        ("key", "s5.claims.allowed", True),  # the list marker is optional
        ("key", "s5.made.up", False),
        ("prefix", "s5", True),
        ("prefix", "s5.claims", True),
        ("prefix", "s9", False),
        ("prefix", "s", False),  # a prefix ends at a segment boundary
    ],
)
def test_catalogue_matching(check: str, value: str, expected: bool) -> None:
    # Protects: A1 and A2 hints can only name real catalogue entries (testing standard, guards).
    cat = load_catalogue()
    got = cat.has_key(value) if check == "key" else cat.has_prefix(value)
    assert got is expected


def test_prefixes_and_lines() -> None:
    cat = load_catalogue()
    assert {"p", "s1", "s2", "s3", "s4", "s5", "s6", "s7"} <= set(cat.prefixes())
    only = cat.lines(["s2"])
    assert only and all(line.startswith("s2.") for line in only.splitlines())
