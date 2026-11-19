# ELCODE Ingestion

The intelligence-pipeline AI service of ELCODE Marketing Intelligence (EL-OS pilot). It turns everything a brand gives the system into structured, reviewable knowledge:

- **Documents** (brand guidelines, persona reports, research, past posts, pasted notes): parse into passages with locations, screen for instruction-like text (A8), classify (A1), extract evidence with exact quotes (A2).
- **Images** (brand photographs, inspiration posters, past posters, colour references): describe (A3).
- **Embeddings** for passages, evidence, photo descriptions, strategy answers and facts, so the app can retrieve the right knowledge into prompts.
- **Brand-wide steps** after a batch of uploads: detect conflicts (A4) and write follow-up questions from gaps (A5).

> Status: **planning**. Nothing is implemented yet. The plan lives in GitHub issues: start from the issue labelled `wayfinder:map` ("Wayfinder map: Ingestion").

## How it fits

```
React app ──► NestJS app (system of record: files, revisions, knowledge, embeddings in pgvector)
                 │  POST /v1/operations  (parse_document, screen_passages, classify_source,
                 │                        extract_evidence, describe_photo, embed_texts,
                 ▼                        detect_conflicts, generate_questions, …)
        elcode-ingestion  (this repo, FastAPI)
           ├─ OpenAI-compatible client ─► self-hosted LLM / VLM
           └─ embedding client          ─► self-hosted embedding model
```

- The app sends a frozen input snapshot (file links, passages, answers). This service returns a structured result with provenance.
- This service never writes app data. The app checks every result, stores it, and owns every review decision.
- Operations are stateless per request.

## Ownership

| Area | Owner | Repo |
|---|---|---|
| Ingestion and intelligence pipeline (this repo) | Mina | `ELCODE-org/elcode-ingestion` |
| Content generation (captions, visuals, revisions) | Makrious | `ELCODE-org/elcode-content-generation` |
| App foundation, contracts, canvas, the 7 package sections | Abdelrahman | `ELCODE-org/elcode-marketing-intelligence` |
| Product and design documentation | team | `ELCODE-org/Marketing-Tool-Documentation` |

Teammates' work is **mocked** here behind ports.

## Planned stack

Python 3.12 · uv · FastAPI · Pydantic v2 · pytest · ruff · mypy. Model access through ports; fakes for development and tests. Details are decided in the Wayfinder map's decision tickets.

## Run it

```bash
uv sync
uv run uvicorn ingestion.main:app --reload
bash scripts/gates.sh
```

## Key references

- [Prompt and Context Engineering Plan (doc 12)](https://github.com/ELCODE-org/Marketing-Tool-Documentation/blob/main/docs/System%20Design/12.Prompt%20and%20Context%20Engineering%20Plan.md), Part A (A1–A8)
- [Brand Strategy Package Data Collection Spec (doc 13)](https://github.com/ELCODE-org/Marketing-Tool-Documentation/blob/main/docs/System%20Design/13.Brand%20Strategy%20Package%20-%20Data%20Collection%20Specification.md)
- [App architecture](https://github.com/ELCODE-org/elcode-marketing-intelligence/blob/main/docs/architecture.md), sections 6, 7 and 10
- Earlier ingestion work (reference only): branch `ingestion` of `ELCODE-org/Marketing-Tool-Documentation`, including spec 14 (ingestion design) and spec 15 (knowledge ingestion and embedding plan)
