# Review checklist (Sonnet reviewer, then the Opus orchestrator)

Review `git diff origin/main...HEAD` against the work order and the decisions it cites. Report findings as a list: `severity (blocker|major|minor) — file:line — problem — suggested fix`. Do not edit code.

## Correctness
- Does it do what the work order's "Done when" says, and nothing outside its allowed files? Were all numbered steps done?
- Edge cases: empty or unreadable input, non-English text, invalid model output, cancellation mid-run, duplicate request_id, timeouts, limits (size, pages, passages).
- Are retries bounded as specified (one repair retry for model output)?

## Project rules (AGENTS.md)
- Model output validated against a schema, with one repair retry; nothing invalid returned.
- Every returned quote verified as a substring of its passage in code.
- No real model or network calls in tests. Fakes are used through ports.
- Brand isolation preserved: no cross-brand ids; `brand_id` is checked.
- Untrusted text stays inside `<untrusted_*>` tags, cannot close them, and is never treated as instructions.
- Provenance on every result: prompt_id@version or parser version, model and model version, schema version, input hash.
- No teammate scope implemented (captions, visuals, the app, storage, knowledge index, retrieval queries, UI).
- Orchestrator-owned files untouched unless the work order allows it.

## Tests (per `docs/agents/testing-standard.md`)
- Invariants enforced as runtime guards in the code, not only asserted in tests.
- Each test cites what it protects. Flag any that don't.
- Would each new test fail under a plausible bug? Flag tautologies and "no exception" assertions.
- Mocks only at the ports; no patching of internals.
- Only the scenarios and tables the work order listed.
- Deterministic inputs (no random text that can change behaviour). Suite under 60 s.
- No weakened or skipped tests; no `type: ignore`/`noqa` without a reason.

## Quality
- mypy-strict friendly types, no `Any` leaks at boundaries, clear names, no dead code, no premature abstraction.
- Matches existing patterns in the codebase.
