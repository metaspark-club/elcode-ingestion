"""Validate structured model responses and make one bounded repair attempt."""

import re
from collections.abc import Callable
from dataclasses import dataclass, replace

from elcode_contracts.models import ProvenanceCall
from pydantic import BaseModel, ValidationError

from ingestion.contracts.envelope import ErrorCode
from ingestion.operations.failure import OperationFailure
from ingestion.ports.model import ModelPort, ModelRequest


@dataclass(frozen=True)
class StructuredResult[T: BaseModel]:
    value: T
    model: str
    model_version: str
    repaired: bool

    def call(self, node: str, prompt: str, output_schema: str = "1.0.0") -> ProvenanceCall:
        return ProvenanceCall(
            node=node,
            prompt=prompt,
            model=f"{self.model}@{self.model_version}",
            output_schema=output_schema,
            attempts=2 if self.repaired else 1,
        )


async def run_structured[T: BaseModel](
    model: ModelPort,
    request: ModelRequest,
    output_type: type[T],
    *,
    check: Callable[[T], list[str]] | None = None,
) -> StructuredResult[T]:
    """Return only validated output, or fail after a single repair."""
    current_request = request
    for attempt in range(2):
        response = await model.complete(current_request)
        text = response.text.strip()
        fence = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", text, re.DOTALL)
        if fence:
            text = fence.group(1)
        try:
            value = output_type.model_validate_json(text)
        except ValidationError as exc:
            errors = [str(error["msg"]) for error in exc.errors()]
        else:
            errors = check(value) if check is not None else []
            if not errors:
                return StructuredResult(
                    value=value,
                    model=response.model,
                    model_version=response.model_version,
                    repaired=attempt == 1,
                )

        if attempt == 1:
            raise OperationFailure(
                ErrorCode.INVALID_OUTPUT, "Model output failed validation after repair."
            )
        error_lines = "\n".join(" ".join(error.splitlines())[:300] for error in errors[:10])
        repair_user = f"{request.user}\nYour previous answer was invalid.\n"
        repair_user += f"{error_lines}\n{response.text}"
        current_request = replace(
            request,
            user=repair_user,
        )

    raise AssertionError("unreachable")
