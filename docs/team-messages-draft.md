# Draft messages (not sent)

## To Abdelrahman (contracts and integration)

Hi Abdelrahman, the ingestion service is built and open as a draft PR:
ELCODE-org/elcode-ingestion#92. It implements `POST /v1/operations` for ten operations, and I have
run it against real open-weight models. Four things need your confirmation before I freeze them:

1. Contracts: please review the request and result shapes in `src/ingestion/contracts` (JSON Schemas
   in `contracts/`). I will move them to `elcode-contracts` once you agree.
2. Auth: I assumed the header `X-Service-Secret`. Is that what the app will send?
3. Embeddings: I assumed 1024 dimensions (bge-m3). Does your pgvector column match?
4. Embedding item types: `passage`, `evidence`, `photo_description`, `asset_record`, `answer`,
   `fact`. Does the app need others?

One product question: when two statements conflict but have different dates (a price of 80 EGP in
January and 120 EGP in September), the service treats it as a change over time, not a conflict.
Undated, it flags the conflict. Do you want dated changes flagged too?

## To the infra owner (names to be confirmed: ask Abdelrahman or the team lead)

Hi, I am the owner of the ingestion service. Which models will run in production, and at what
endpoints? What I have measured on the SovereignEG test endpoint (synthetic data):

- Chat and vision: `Qwen3.8-27B-FP8` passes the injection-screen and classify gates and the extract
  gate, and describes photos correctly. Small models (4B to 12B) flag clean text as attacks and
  invent image defects, so I would not use them for the screen or photos.
- Embeddings: `bge-m3` (1024 dimensions).
- The service needs an OpenAI-compatible `/chat/completions` endpoint. If it does not support
  strict `json_schema` output, set `INGESTION_MODEL_JSON_MODE=json_object`.
- Embeddings need an OpenAI-compatible `/embeddings` endpoint.

Please also tell me the expected rate limits and the timeout, so I can set the worker concurrency.
