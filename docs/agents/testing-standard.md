# Testing standard

**Goal:** the strongest guarantees for the least test code. We check where bugs actually happen in an ingestion pipeline: broken invariants, broken contracts, wrong operation behaviour, fragile parsing and poor output quality. We do not write tests that restate the code.

Applies to every agent: the orchestrator, Claude subagents and OpenCode workers. (Adapted from `elcode-content-generation` so both AI repos test the same way.)

## The layers, in order of value per cost

| # | Layer | What it protects | Where it lives | When it runs |
|---|---|---|---|---|
| 1 | **Static checks** | Type errors, dead code, style | mypy strict, ruff, Pydantic models at every boundary | Every gate run |
| 2 | **Runtime guards** | Product invariants, in production too | Validators inside the code (`checks.py` next to each agent, `operations/guards.py`) | Every real request |
| 3 | **Contract tests** | Integration with the app (Abdelrahman) | `tests/contract/`: shared invalid input fixtures are rejected, and every operation's output validates against its shared result schema | Every gate run |
| 4 | **Scenario tests** | The behaviour of each operation end to end | `tests/e2e/test_<operation>.py`: one table-driven file per operation, run on fake models | Every gate run |
| 5 | **Focused logic tests** | Tricky deterministic code only | `tests/unit/<area>/`, table-driven, plus `hypothesis` where the input space is large | Every gate run |
| 6 | **Evals** | Output quality (extraction, classification, screening, descriptions, retrieval) | `evals/`: doc 12 §12 sets, scored by the harness | Before release and on prompt or model changes, not per PR |

### 2. Runtime guards (preferred over tests)

| Invariant | Guard |
|---|---|
| Model output matches its schema | Validate, one repair retry, then fail the operation (never return invalid output) |
| Every extracted quote is a real substring of its passage | Quote verifier after A2; failing items are dropped or flagged, never returned as verified |
| Screen quotes are real substrings; every submitted label is answered once | Semantic validator after A8 |
| Section hints and field keys exist in the field catalogue | Catalogue check after A1 and A2 |
| Untrusted text cannot close its tag | Escaping in the prompt renderer |
| No cross-brand ids in input or output | Brand scope check |
| Passage and file limits hold (20 MB, 200 pages, 2,000 passages, 600 words per passage) | Checks in the parsers |
| Cancellation is respected | Check between steps of long operations |

A guard gets **one** scenario test proving it fires. It does not get a unit test for every input variation.

### 4. Scenario tests
One file per operation; each scenario is a table row (name, input fixture, fake-model script, expected outcome). Standard rows:

| Scenario | Applies to |
|---|---|
| Happy path | all operations |
| Injection inside untrusted text (including a fake closing tag) | screen, classify, extract |
| Fabricated quote from the model | extract, screen |
| Unknown field key or section prefix from the model | classify, extract |
| Unreadable or scanned file; non-English text | parse |
| Second brand (isolation) | all operations |
| Invalid model output, recovered by repair | all model-backed operations |
| Invalid model output twice, failing cleanly | all model-backed operations |
| Cancel mid-run | long operations |
| Duplicate `request_id` (same payload / different payload) | API level, once |

Aim for 5–10 rows per operation.

### 5. Focused logic tests: allowed only here
Parsers and chunking (headings, tables, page spans, header and footer removal), language detection (including names and identifiers, which must not flip English text), prompt renderer escaping, idempotency `input_hash` stability. Prefer one test with 12 rows over 12 tests. Use real small documents generated in the test, not committed binaries over 50 KB.

## Rules

1. **Every test protects something named:** a decision ticket title, a doc 12 rule, or a bug. No citation, no test.
2. **Mock only at the ports** (ModelPort, VisionModelPort, EmbeddingPort, FilePort), using the fakes in `adapters/fakes/`.
3. **Test behaviour, not structure.** Assert on operation results and guard outcomes, never on internal calls.
4. **The "would it catch a bug?" check.** If a test would not fail under a plausible bug, delete it.
5. **No coverage targets.**
6. **The suite stays fast:** under 60 seconds, no sleeps, no network.
7. **Deterministic inputs.** No random text that can change behaviour (random IDs once flipped a language detector and showed up only as an intermittent failure).
8. **Workers don't invent test volume.** Only the scenarios and tables the work order lists, plus a reproduction for any bug found.
9. **Bugs become rows.** A later bug gets one new row, never a new file.
10. **Delete freely** tests made redundant by a type, a guard or a scenario.

## Anti-patterns (rejected in review)
A test per function; mocking internal collaborators; snapshot tests of whole prompts; tests that re-implement the logic; "no exception" as the only assertion; quality judgements as unit tests; duplicated fixture files.
