"""Check the live ingestion service against the app worker's contracts 0.3.0 wire format."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import time
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid4, uuid5

import httpx

JsonObject = dict[str, Any]
CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "elcode-contracts"
OPERATIONS_PATH = "/v1/operations"
POLL_TIMEOUT = 60
POLL_STATES = {"queued", "running"}

SCHEMA_KEYWORDS = {
    "$schema",
    "$id",
    "title",
    "description",
    "default",
    "x-schema-version",
    "$ref",
    "type",
    "const",
    "enum",
    "anyOf",
    "oneOf",
    "required",
    "properties",
    "patternProperties",
    "additionalProperties",
    "items",
    "minItems",
    "maxItems",
    "minLength",
    "maxLength",
    "pattern",
    "minimum",
    "maximum",
}
JSON_TYPES: dict[str, type[object]] = {
    "null": type(None),
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
}


class CheckError(ValueError):
    """A failure that can be reported on one line."""


class Mismatch(CheckError):
    def __init__(self, path: str, expected: str, got: str) -> None:
        super().__init__(f"{path} expected {expected}, got {got}")
        self.path = path


def load_object(path: Path) -> JsonObject:
    value: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise CheckError(f"{path.name} expected a JSON object")
    return value


class Schemas:
    """Read the Draft 2020-12 subset used by the 0.3.0 ingestion schemas, including local refs."""

    def __init__(self, contracts_dir: Path) -> None:
        self.directory = contracts_dir / "schemas"
        self.loaded: dict[str, JsonObject] = {}

    def load(self, name: str) -> JsonObject:
        if not re.fullmatch(r"[a-z0-9-]+\.json", name):
            raise CheckError(f"Unsupported schema reference {name!r}")
        if name not in self.loaded:
            schema = load_object(self.directory / name)
            if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
                raise CheckError(f"{name} expected a Draft 2020-12 schema")
            if schema.get("$id") != name:
                raise CheckError(f"{name} expected a matching $id")
            self._check_keywords(schema, name)
            self.loaded[name] = schema
        return self.loaded[name]

    def _check_keywords(self, schema: JsonObject, name: str) -> None:
        if unknown := schema.keys() - SCHEMA_KEYWORDS:
            raise CheckError(f"{name} uses unsupported schema keyword {min(unknown)!r}")
        if "$ref" in schema:
            self.load(schema["$ref"])
        for keyword in ("properties", "patternProperties"):
            for child in schema.get(keyword, {}).values():
                self._check_keywords(child, name)
        for keyword in ("anyOf", "oneOf"):
            for child in schema.get(keyword, []):
                self._check_keywords(child, name)
        for keyword in ("items", "additionalProperties"):
            if isinstance(child := schema.get(keyword), dict):
                self._check_keywords(child, name)

    def validate(self, name: str, value: object, path: str) -> None:
        self._validate(self.load(name), value, path)

    def _validate(self, schema: JsonObject, value: object, path: str) -> None:
        if "$ref" in schema:
            self.validate(schema["$ref"], value, path)
        if "type" in schema:
            expected = schema["type"]
            types = [expected] if isinstance(expected, str) else expected
            if not any(matches_type(value, kind) for kind in types):
                raise Mismatch(path, " or ".join(types), display(value))
        if "const" in schema and not same_value(value, schema["const"]):
            raise Mismatch(path, display(schema["const"]), display(value))
        if "enum" in schema and not any(same_value(value, option) for option in schema["enum"]):
            raise Mismatch(path, f"one of {display(schema['enum'], limit=320)}", display(value))
        for keyword in ("anyOf", "oneOf"):
            if keyword in schema:
                self._validate_choices(schema[keyword], value, path, keyword)

        if isinstance(value, dict):
            self._validate_object(schema, value, path)
        elif isinstance(value, list):
            check_bounds(schema, len(value), path, "minItems", "maxItems", "items")
            if "items" in schema:
                for i, item in enumerate(value):
                    self._validate(schema["items"], item, f"{path}[{i}]")
        elif isinstance(value, str):
            check_bounds(schema, len(value), path, "minLength", "maxLength", "characters")
            if "pattern" in schema and not matches_pattern(schema["pattern"], value):
                raise Mismatch(path, f"pattern {schema['pattern']!r}", display(value))
        elif type(value) in (int, float):
            check_bounds(schema, cast(int | float, value), path, "minimum", "maximum")

    def _validate_choices(
        self, choices: list[JsonObject], value: object, path: str, keyword: str
    ) -> None:
        errors: list[Mismatch] = []
        for choice in choices:
            try:
                self._validate(choice, value, path)
            except Mismatch as error:
                errors.append(error)
            else:
                if keyword == "anyOf":
                    return
        matches = len(choices) - len(errors)
        if matches == 0:
            raise max(errors, key=lambda error: len(error.path))
        if matches > 1:
            raise Mismatch(path, "exactly one matching schema", f"{matches} matches")

    def _validate_object(self, schema: JsonObject, value: JsonObject, path: str) -> None:
        for key in schema.get("required", []):
            if key not in value:
                raise Mismatch(f"{path}.{key}", "required field", "missing")
        properties = schema.get("properties", {})
        patterns = schema.get("patternProperties", {})
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            field = f"{path}.{key}"
            matching = [
                child for pattern, child in patterns.items() if matches_pattern(pattern, key)
            ]
            if key in properties:
                matching.insert(0, properties[key])
            if not matching:
                if additional is False:
                    raise Mismatch(field, "field absent", display(item))
                if isinstance(additional, dict):
                    matching.append(additional)
            for child in matching:
                self._validate(child, item, field)


def matches_type(value: object, kind: str) -> bool:
    if kind in {"number", "integer"}:
        if type(value) is int:
            return True
        return (
            isinstance(value, float)
            and math.isfinite(value)
            and (kind == "number" or value.is_integer())
        )
    return isinstance(value, JSON_TYPES[kind])


def matches_pattern(pattern: str, value: str) -> bool:
    if pattern.endswith("$"):
        pattern = pattern[:-1] + r"\Z"
    return re.search(pattern, value) is not None


def same_value(value: object, expected: object) -> bool:
    # The contracts use scalar const/enum values. JSON booleans are distinct from numbers.
    if isinstance(value, bool) or isinstance(expected, bool):
        return value is expected
    return value == expected


def display(value: object, limit: int = 128) -> str:
    text = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    return text if len(text) <= limit else f"{text[:limit]}..."


def check_bounds(
    schema: JsonObject, number: int | float, path: str, lower: str, upper: str, unit: str = ""
) -> None:
    suffix = f" {unit}" if unit else ""
    if lower in schema and number < schema[lower]:
        raise Mismatch(path, f"at least {schema[lower]}{suffix}", f"{number}{suffix}")
    if upper in schema and number > schema[upper]:
        raise Mismatch(path, f"at most {schema[upper]}{suffix}", f"{number}{suffix}")


def build_request(
    operation: str,
    payload: JsonObject,
    *,
    request_id: str,
    brand_id: str,
    snapshot_id: str,
) -> JsonObject:
    # Some fixtures name the revision directly. The remaining fixture sources need synthetic
    # revision IDs to satisfy the dependency rules in the shared input schemas.
    sources: list[str] = []
    match operation:
        case (
            "ingestion.screen_passages" | "ingestion.classify_source" | "ingestion.extract_evidence"
        ):
            sources = ["document"]
        case "ingestion.detect_conflicts":
            sources = [
                item["source"] for cluster in payload["clusters"] for item in cluster["statements"]
            ]
        case "ingestion.suggest_answers":
            sources = [item["source"] for item in payload["evidence"]]
    source_ids = [
        str(uuid5(NAMESPACE_URL, f"app-compat/{brand_id}/{source}"))
        for source in dict.fromkeys(sources)
    ]
    if "source_revision_id" in payload:
        source_ids.append(payload["source_revision_id"])
    dependencies = [
        {"record_type": "source_revision", "record_id": source_id, "revision": 1}
        for source_id in source_ids
    ]
    if operation == "ingestion.analyse_answers":
        dependencies.extend(
            {"record_type": "answer_revision", "record_id": answer["answer_id"], "revision": 1}
            for answer in payload["answers"]
        )
    # The 0.3.0 input fixtures use ASCII keys and no fractional numbers. For these inputs,
    # sorted, compact UTF-8 JSON matches the worker's canonicalJson in input-hash.ts.
    canonical = json.dumps(
        {"input": payload, "dependsOn": dependencies},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    return {
        "schema_version": 2,
        "request_id": request_id,
        "brand_id": brand_id,
        "operation_type": operation,
        "snapshot_id": snapshot_id,
        "input_hash": f"sha256:{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}",
        "depends_on": dependencies,
        "input": payload,
    }


def require_identity(body: JsonObject, expected: JsonObject, stage: str) -> None:
    for field, value in expected.items():
        if body[field] != value:
            raise Mismatch(f"{stage}.{field}", display(value), display(body[field]))


def decode_response(response: httpx.Response, stage: str, schemas: Schemas) -> object:
    try:
        body: object = response.json()
    except ValueError:
        raise Mismatch(
            f"{stage} HTTP {response.status_code}", "JSON response", "non-JSON"
        ) from None
    if response.is_success:
        return body

    stage = f"{stage} HTTP {response.status_code}"
    if isinstance(body, dict) and isinstance(detail := body.get("detail"), list) and detail:
        issue = detail[0]
        if isinstance(issue, dict) and isinstance(location := issue.get("loc"), list):
            path = ".".join(map(str, location))
            expected = (
                "string"
                if issue.get("type") == "string_type"
                else str(issue.get("msg", "valid input"))
            )
            got = display(issue["input"]) if "input" in issue else "missing"
            raise Mismatch(f"{stage} {path}", expected, got)
    schemas.validate("error.json", body, stage)
    error = cast(JsonObject, body)
    raise Mismatch(stage, "successful response", f"error {display(error['code'])}")


def prerequisite(request: JsonObject, code: str) -> str | None:
    operation = request["operation_type"]
    if (
        operation in {"ingestion.parse_document", "ingestion.describe_photo"}
        and "file_url" in request["input"]
        and code == "file_unreadable"
    ):
        return f"fixture URL needs a readable file ({code})"
    if (
        operation in {"ingestion.describe_photo", "ingestion.embed_texts"}
        and code == "model_unavailable"
    ):
        return f"operation needs an available model ({code})"
    return None


def check_operation(
    client: httpx.Client, schemas: Schemas, request: JsonObject, output_schema: str
) -> str | None:
    submitted = decode_response(client.post(OPERATIONS_PATH, json=request), "submit", schemas)
    schemas.validate("operation-submission.json", submitted, "submit")
    submission = cast(JsonObject, submitted)
    require_identity(submission, {"request_id": request["request_id"]}, "submit")

    identity = {"operation_id": submission["operation_id"], "request_id": request["request_id"]}
    path = f"{OPERATIONS_PATH}/{quote(submission['operation_id'], safe='')}"
    deadline = time.monotonic() + POLL_TIMEOUT
    delay = 0.2
    while True:
        polled = decode_response(client.get(path), "status", schemas)
        schemas.validate("operation-status.json", polled, "status")
        status = cast(JsonObject, polled)
        require_identity(status, identity, "status")
        state = status["state"]
        if state not in POLL_STATES:
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Mismatch("status.state", f"terminal state within {POLL_TIMEOUT}s", display(state))
        time.sleep(min(delay, remaining))
        delay = min(delay * 2, 2)

    if state == "failed":
        code = status["error"]["code"]
        if reason := prerequisite(request, code):
            return reason
        raise Mismatch("status.state", '"succeeded"', f'"failed" (error.code={display(code)})')
    if state != "succeeded":
        raise Mismatch("status.state", '"succeeded"', display(state))

    fetched = decode_response(client.get(f"{path}/result"), "result", schemas)
    schemas.validate("operation-result.json", fetched, "result")
    result = cast(JsonObject, fetched)
    for field in ("brand_id", "operation_type", "snapshot_id", "input_hash"):
        identity[field] = request[field]
    require_identity(result, identity, "result")
    schemas.validate(output_schema, result["output"], "result.output")
    return None


def report(message: str, secret: str) -> None:
    for spelling in (secret, json.dumps(secret, ensure_ascii=True)[1:-1], repr(secret)[1:-1]):
        message = message.replace(spelling, "[redacted]")
    print(" ".join(message.splitlines()))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--secret", default=os.environ.get("INGESTION_SERVICE_SECRET"))
    parser.add_argument("--contracts-dir", type=Path, default=CONTRACTS_DIR)
    parser.add_argument("--only", metavar="OPERATION")
    args = parser.parse_args()
    secret: str | None = args.secret
    if not secret:
        parser.error("set INGESTION_SERVICE_SECRET or pass --secret")

    schemas = Schemas(args.contracts_dir)
    try:
        manifest = load_object(args.contracts_dir / "package.json")
        if manifest.get("version") != "0.3.0":
            raise Mismatch("contracts package.version", '"0.3.0"', display(manifest.get("version")))
        operations = [
            op for op in schemas.load("operation-type.json")["enum"] if op.startswith("ingestion.")
        ]
        if args.only:
            operation = (
                args.only if args.only.startswith("ingestion.") else f"ingestion.{args.only}"
            )
            if operation not in operations:
                raise CheckError(f"Unknown ingestion operation {operation!r}")
            operations = [operation]
        for name in (
            "operation-request",
            "operation-submission",
            "operation-status",
            "operation-result",
            "error",
        ):
            schemas.load(f"{name}.json")
    except (CheckError, OSError, json.JSONDecodeError) as error:
        report(f"FAIL setup: {error}", secret)
        return 1

    counts = dict.fromkeys(("PASS", "FAIL", "SKIP"), 0)
    brand_id = str(uuid4())
    headers = {
        "X-Service-Secret": secret,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    with httpx.Client(
        base_url=args.base_url, headers=headers, timeout=10, trust_env=False
    ) as client:
        for operation in operations:
            status, reason = "PASS", None
            try:
                stem = operation.replace(".", "-").replace("_", "-")
                input_schema, output_schema = f"{stem}-input", f"{stem}-output.json"
                schemas.load(output_schema)
                fixture = "signed-file" if operation == "ingestion.parse_document" else "happy-path"
                payload = load_object(
                    args.contracts_dir / "fixtures" / input_schema / "valid" / f"{fixture}.json"
                )
                schemas.validate(f"{input_schema}.json", payload, "request.input")
                request = build_request(
                    operation,
                    payload,
                    request_id=str(uuid4()),
                    brand_id=brand_id,
                    snapshot_id=str(uuid4()),
                )
                schemas.validate("operation-request.json", request, "request")
                if reason := check_operation(client, schemas, request, output_schema):
                    status = "SKIP"
            except (CheckError, OSError, json.JSONDecodeError) as error:
                status, reason = "FAIL", str(error)
            except httpx.HTTPError as error:
                status, reason = (
                    "FAIL",
                    f"HTTP transport expected a response, got {type(error).__name__}",
                )
            counts[status] += 1
            report(f"{operation} {status}" + (f" - {reason}" if reason else ""), secret)

    report("Summary: " + ", ".join(f"{count} {status}" for status, count in counts.items()), secret)
    return int(counts["FAIL"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
