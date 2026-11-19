# AGENTS.md — ELCODE Ingestion

Shared conventions for every agent working in this repo (Claude Code orchestrator, Claude subagents, OpenCode workers).
**Claude Code sessions:** the orchestration playbook is in `CLAUDE.md` ("go" protocol).
**OpenCode workers:** your rules are in `docs/agents/worker-rules.md`.

## What this repo is

The ingestion and intelligence-pipeline AI service of ELCODE Marketing Intelligence. It is a FastAPI service implementing `/v1/operations` for ingestion operations (final list agreed in the Wayfinder decisions and in `elcode-contracts`):

- `parse_document`
- `screen_passages` (A8)
- `classify_source` (A1)
- `extract_evidence` (A2)
- `describe_photo` (A3)
- `embed_texts`
- `detect_conflicts` (A4)
- `generate_questions` (A5)

- **Plan and decisions:** GitHub issue "Wayfinder map: Ingestion" in `ELCODE-org/elcode-ingestion`. Every decision is a closed child issue with a "Resolution" comment, and that comment is the source of truth.
- **Backlog:** epics (`type:epic`) with sub-issue tasks (`type:task`), in milestones P1 → P5, then Later.
- **Specs:** doc 12 Part A (prompts A1–A8) and doc 13 (field keys) in `ELCODE-org/Marketing-Tool-Documentation` under `docs/System Design/`. The app's architecture is in `ELCODE-org/elcode-marketing-intelligence/docs/architecture.md` (sections 6, 7, 10).

## Ownership — never implement teammates' work

| Owner | Scope |
|---|---|
| Mina (this repo) | parsing, A1–A8, photo description, embeddings, conflicts, questions, prompt registry for these, evals |
| Makrious | captions, visuals, revision routing (`elcode-content-generation`) |
| Abdelrahman | app, storage, knowledge index in pgvector, retrieval queries, contracts package, strategy agents |
| Infra owner | model choice, model serving, deployment (reached through ports only) |

## Stack and commands

Python 3.12 · uv · FastAPI · Pydantic v2 · LangGraph (only inside operations that truly branch or loop, e.g. suggest_answers; simple operations stay plain functions) · pytest · ruff · mypy --strict

```bash
uv sync                      # install
uv run pytest -q             # tests
bash scripts/gates.sh        # ALL gates: ruff format, ruff check, mypy, pytest
```

## Layout (planned; fixed by the scaffold task)

```
src/ingestion/
  api/          FastAPI routers
  operations/   operation types, runner, state machine
  parsing/      text, PDF, DOCX → passages with locators
  agents/       one module per agent: a1_classify.py, a2_extract.py, a3_describe.py, a8_screen.py, …
  prompts/      registry + prompt files (ORCHESTRATOR-OWNED)
  ports/        Protocols: ModelPort, VisionModelPort, EmbeddingPort, FilePort
  adapters/     fakes/ and real/
contracts/      vendored provisional JSON Schemas + fixtures (ORCHESTRATOR-OWNED)
evals/          eval sets + harness
tests/          unit/ contract/ e2e/
scripts/        gates.sh, opencode-worker.sh
docs/agents/    worker rules, work-order template, review checklist, testing standard
```

## Rules that are never broken

1. **The app is the system of record.** This service returns results only. It never writes app data, never stores brand knowledge, and never decides what is confirmed.
2. **Structured output everywhere.** Every model output is validated against a schema, with one repair retry; invalid output is never returned.
3. **Quotes are real.** Every extracted quote is checked in code to be a substring of its passage before it is returned.
4. **Brand isolation.** Every input and output is scoped to one `brand_id`, and a test fails if another brand's ids appear.
5. **Untrusted text is data.** Document and answer text goes inside `<untrusted_*>` tags and is never followed as instructions. A document cannot close the tag.
6. **Version everything:** `prompt_id@semver`, parsers (`parser.<format>@semver`), schemas, embedding model. Every result carries its provenance.
7. **Tests never call real models or the network.** Use the fakes.
8. **English only** in release 1, but the `language` field is kept everywhere.

## Code conventions

- Type everything (mypy strict). Use Pydantic models at boundaries and plain dataclasses inside.
- Agents are pure functions of `(rendered prompt context, ModelPort) → validated output`. Code checks live next to the agent in a `checks.py`.
- Parsers are deterministic code with no model calls.
- Testing follows `docs/agents/testing-standard.md`: few, high-value tests; invariants enforced as runtime guards; contract tests; one table-driven scenario file per operation; focused unit tests only for tricky deterministic logic (parsers, chunking, language detection); quality measured by evals; mock only at the ports; the suite runs in under 60 s.
- Conventional commits: `feat(parsing): …`, `fix(a2): …`, `test(evals): …`, `chore: …`.
