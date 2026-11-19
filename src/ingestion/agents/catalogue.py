"""The field catalogue (doc 13): the keys evidence can be linked to."""

import json
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "contracts" / "field-catalogue.json"


def _normal(key: str) -> str:
    return key.replace("[]", "")


@dataclass(frozen=True)
class Field:
    key: str
    label: str


@dataclass(frozen=True)
class Catalogue:
    fields: tuple[Field, ...]

    def has_key(self, key: str) -> bool:
        """True for a catalogue key, with or without the list marker `[]`."""
        return _normal(key) in {_normal(f.key) for f in self.fields}

    def has_prefix(self, prefix: str) -> bool:
        """True when some key equals the prefix or sits below it (`s5` or `s5.claims`)."""
        return any(
            _normal(f.key) == prefix or _normal(f.key).startswith(prefix + ".") for f in self.fields
        )

    def prefixes(self) -> list[str]:
        """The top-level prefixes (`p`, `s1` ...), sorted."""
        return sorted({_normal(f.key).split(".")[0] for f in self.fields})

    def lines(self, prefixes: list[str] | None = None) -> str:
        """`key | label` lines for a prompt, limited to the given prefixes when any are given."""
        chosen = [
            f
            for f in self.fields
            if not prefixes
            or any(_normal(f.key) == p or _normal(f.key).startswith(p + ".") for p in prefixes)
        ]
        return "\n".join(f"{f.key} | {f.label}" for f in chosen)


def load_catalogue(path: Path = DEFAULT_PATH) -> Catalogue:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return Catalogue(tuple(Field(key=item["key"], label=item["label"]) for item in raw))
