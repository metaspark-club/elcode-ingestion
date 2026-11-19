"""Render prompt variables without interpreting untrusted content."""

import re
from collections.abc import Mapping

from ingestion.prompts.registry import Prompt, PromptDefinitionError

_PLACEHOLDER = re.compile(r"{{([a-zA-Z_][a-zA-Z0-9_]*)}}")
_UNTRUSTED_TAG = re.compile(r"<(?=/?untrusted_)", re.IGNORECASE)


class MissingVariableError(ValueError):
    """A required prompt variable was not supplied."""


class UnexpectedVariableError(ValueError):
    """A caller supplied an undeclared prompt variable."""


def _check(prompt: Prompt, variables: Mapping[str, str]) -> None:
    required = set(prompt.variables)
    missing = required - variables.keys()
    if missing:
        raise MissingVariableError(f"Missing variables: {sorted(missing)}")
    extra = variables.keys() - required
    if extra:
        raise UnexpectedVariableError(f"Unexpected variables: {sorted(extra)}")


def _substitute(template: str, prompt: Prompt, variables: Mapping[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        value = variables[name]
        if name in prompt.untrusted:
            value = _UNTRUSTED_TAG.sub("&lt;", value)
            return f"<untrusted_{name}>\n{value}\n</untrusted_{name}>"
        return value

    return _PLACEHOLDER.sub(replace, template)


def render(prompt: Prompt, variables: Mapping[str, str]) -> str:
    _check(prompt, variables)
    return _substitute(prompt.template, prompt, variables)


_SYSTEM_MARKER = "=== SYSTEM ==="
_USER_MARKER = "=== USER ==="


def render_messages(prompt: Prompt, variables: Mapping[str, str]) -> tuple[str, str]:
    """Render a prompt whose template has `=== SYSTEM ===` and `=== USER ===` sections.

    The template (trusted) is split before any variable is substituted, so untrusted text can
    never move the boundary between the two messages.
    """
    _check(prompt, variables)
    head, sep, user_template = prompt.template.partition(_USER_MARKER)
    system_template = head.removeprefix(_SYSTEM_MARKER) if head.startswith(_SYSTEM_MARKER) else None
    if not sep or system_template is None:
        raise PromptDefinitionError(f"{prompt.ref} lacks SYSTEM and USER sections")
    return (
        _substitute(system_template.strip(), prompt, variables),
        _substitute(user_template.strip(), prompt, variables),
    )
