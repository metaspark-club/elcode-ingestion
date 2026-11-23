# Shared ingestion contracts

[ELCODE-org/elcode-contracts](https://github.com/ELCODE-org/elcode-contracts/tree/59ead66)
owns the operation schemas, fixtures and generated Python models. This service uses
`elcode-contracts` 0.3.0 from commit `59ead66`, under `vendor/elcode-contracts/python`.
The field catalogue stays in `contracts/field-catalogue.json`.

## HTTP integration

Requests use schema version `2`, UUIDs for `request_id`, `brand_id` and `snapshot_id`,
a `sha256:` hash with 64 lowercase hex digits, and a `depends_on` array of exact
revision pins. The app sends `X-Service-Secret` on each operation request.

| Operation | Required revision pins |
| --- | --- |
| `ingestion.parse_document`, `ingestion.describe_photo` | `source_revision` with `record_id` equal to `source_revision_id` |
| `ingestion.screen_passages`, `ingestion.classify_source`, `ingestion.extract_evidence` | `source_revision` for the source |
| `ingestion.detect_conflicts`, `ingestion.suggest_answers` | `source_revision` for each source revision represented in the statements or evidence |
| `ingestion.analyse_answers` | Exactly one `answer_revision` per answer, keyed by the UUID `answer_id` |
| `ingestion.embed_texts`, `ingestion.generate_questions` | No required pins |

Use revision UUIDs as the `source` values for conflicts and suggestions when
the caller can supply them. With source labels, ingestion can check the number
of distinct references and pins. The app owns the mapping from labels to revisions,
brand membership, and signed URL issuance. The service checks the HTTPS URL shape
and fetches it through the existing allow-listed file adapter.

Submission returns `202` for a new operation and `200` with `created: false` for
a replay. Reusing a request ID with another hash or brand returns `409`.
Status and cancellation return `state` and may include `stage` and
`progress_percent`. Failed statuses carry `error`. The result endpoint returns
`200` with the result and echoed `brand_id`, `202` with status while queued or
running, and `409` with status after failure or cancellation. Other errors use
a bare `ErrorInfo` body. Model provenance records the validation attempts in
`calls[].attempts` and the schema version in `calls[].output_schema`.

Document parsing accepts replacement text or a signed `file_url` with a
`mime_type`. Photos use a signed `file_url` with a `media_type`. Both carry
`source_revision_id`. Passage locators carry document positions. Extraction
returns the shared `type` and `support_level` fields. The embedding contract
fixes vectors at 1024 dimensions.

For a database cutover, let existing provisional operations finish before
deploying version 2. Submit unfinished work again using new request IDs and
v2 envelopes. The store keeps provisional rows and the v2 API reads v2 rows.

## Refreshing the vendored release

1. Check out the chosen release of `elcode-contracts`. Copy its `generated/python`
   into `vendor/elcode-contracts/python` and record the release and commit in
   the vendor README and this guide.
2. Update the package version in `pyproject.toml` and run `uv lock`.
3. Run `uv run python scripts/sync_contract_fixtures.py <shared-checkout>` to
   refresh the offline test cases from that checkout. Update the affected
   handlers for any schema changes and run `bash scripts/gates.sh`.
