"""Render prompt variables without interpreting untrusted content."""

import re
from collections.abc import Mapping

from ingestion.prompts.registry import Prompt

_PLACEHOLDER = re.compile(r"{{([a-zA-Z_][a-zA-Z0-9_]*)}}")
_UNTRUSTED_TAG = re.compile(r"<(?=/?untrusted_)", re.IGNORECASE)


class MissingVariableError(ValueError):
    """A required prompt variable was not supplied."""


class UnexpectedVariableError(ValueError):
    """A caller supplied an undeclared prompt variable."""


def render(prompt: Prompt, variables: Mapping[str, str]) -> str:
    required = set(prompt.variables)
    missing = required - variables.keys()
    if missing:
        raise MissingVariableError(f"Missing variables: {sorted(missing)}")
    extra = variables.keys() - required
    if extra:
        raise UnexpectedVariableError(f"Unexpected variables: {sorted(extra)}")

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        value = variables[name]
        if name in prompt.untrusted:
            value = _UNTRUSTED_TAG.sub("&lt;", value)
            return f"<untrusted_{name}>\n{value}\n</untrusted_{name}>"
        return value

    return _PLACEHOLDER.sub(replace, prompt.template)
