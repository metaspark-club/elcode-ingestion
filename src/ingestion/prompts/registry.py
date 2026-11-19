"""Load versioned prompt definitions from disk."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

_SEMVER = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
)
_NAME = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")
_PLACEHOLDER = re.compile(r"{{([a-zA-Z_][a-zA-Z0-9_]*)}}")


class UnknownPromptError(LookupError):
    """The requested prompt does not exist."""


class PromptDefinitionError(ValueError):
    """A prompt definition is invalid."""


@dataclass(frozen=True)
class Prompt:
    id: str
    version: str
    template: str
    variables: tuple[str, ...]
    untrusted: tuple[str, ...]

    @property
    def ref(self) -> str:
        return f"{self.id}@{self.version}"


def _version_key(version: str) -> tuple[int, int, int, int, tuple[tuple[int, int | str], ...]]:
    match = _SEMVER.fullmatch(version)
    if match is None:
        raise ValueError("Invalid semantic version")
    prerelease = match.group(4)
    parts: list[tuple[int, int | str]] = []
    if prerelease:
        for part in prerelease.split("."):
            if part.isdigit():
                if len(part) > 1 and part.startswith("0"):
                    raise ValueError("Invalid numeric prerelease identifier")
                parts.append((0, int(part)))
            else:
                parts.append((1, part))
    return (
        int(match.group(1)),
        int(match.group(2)),
        int(match.group(3)),
        int(prerelease is None),
        tuple(parts),
    )


def _valid_id(prompt_id: str) -> bool:
    return (
        bool(prompt_id)
        and prompt_id not in {".", ".."}
        and not any(char in prompt_id for char in ("/", "\\", "@", "\x00", ":"))
    )


class PromptRegistry:
    def __init__(self, root: Path) -> None:
        self.root = root

    def get(self, ref: str) -> Prompt:
        try:
            prompt_id, version = ref.split("@")
            if not _valid_id(prompt_id):
                raise ValueError("Invalid prompt id")
            _version_key(version)
        except ValueError as exc:
            raise UnknownPromptError(ref) from exc

        directory = self.root / prompt_id
        metadata_path = directory / f"{version}.json"
        template_path = directory / f"{version}.md"
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            template = template_path.read_text(encoding="utf-8")
        except FileNotFoundError as exc:
            raise UnknownPromptError(ref) from exc
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise PromptDefinitionError(f"Cannot load {ref}") from exc

        if not isinstance(metadata, dict):
            raise PromptDefinitionError(f"Invalid metadata for {ref}")
        if metadata.get("id") != prompt_id or metadata.get("version") != version:
            raise PromptDefinitionError(f"Metadata does not match path for {ref}")
        variables = metadata.get("variables")
        untrusted = metadata.get("untrusted")
        if (
            not isinstance(metadata.get("description"), str)
            or not isinstance(variables, list)
            or not isinstance(untrusted, list)
            or not all(isinstance(name, str) and _NAME.fullmatch(name) for name in variables)
            or not all(isinstance(name, str) and _NAME.fullmatch(name) for name in untrusted)
            or len(set(variables)) != len(variables)
            or len(set(untrusted)) != len(untrusted)
            or not set(untrusted) <= set(variables)
            or set(_PLACEHOLDER.findall(template)) != set(variables)
        ):
            raise PromptDefinitionError(f"Invalid metadata or template for {ref}")
        return Prompt(prompt_id, version, template, tuple(variables), tuple(untrusted))

    def latest(self, prompt_id: str) -> Prompt:
        if not _valid_id(prompt_id):
            raise UnknownPromptError(prompt_id)
        versions = []
        for path in (self.root / prompt_id).glob("*.json"):
            try:
                key = _version_key(path.stem)
            except ValueError:
                continue
            versions.append((key, path.stem))
        if not versions:
            raise UnknownPromptError(prompt_id)
        return self.get(f"{prompt_id}@{max(versions)[1]}")
