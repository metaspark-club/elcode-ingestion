# FIX-07 extraction evaluation

One paired run compared `ingest.doc_extractor@1.2.0` and
`ingest.doc_extractor@1.3.0` on `SovereignEG/Qwen3.8-27B-FP8` at temperature
zero in JSON object mode. Both versions used the same passages, field
catalogue, structured validation, repair limit, and quote checks.

The labelled split has six documents, 40 expected facts, and 15 examples of
document metadata. Four other documents were held out from prompt development.
The website and rate card have 10 fact labels between them. The Arabic welcome
text tests English-only extraction, and the scanned flyer ended at
`NO_TEXT_LAYER` without a model request. A/B order was randomized per document
and the version key was opened after item judgments were recorded.

| Metric | Labelled 1.2.0 | Labelled 1.3.0 | Holdout 1.2.0 | Holdout 1.3.0 |
| --- | ---: | ---: | ---: | ---: |
| Type precision on linked items | 62.2% (23/37) | 86.1% (31/36) | 70.0% (7/10) | 90.0% (9/10) |
| Business-fact recall | 95.0% (38/40) | 95.0% (38/40) | 100% (10/10) | 100% (10/10) |
| Metadata leakage | 9.2% (11/120) | 0% (0/80) | 14.8% (4/27) | 0% (0/15) |
| Duplicate rate | 0% (0/120) | 0% (0/80) | 0% (0/27) | 0% (0/15) |
| Prompt tokens | 77,524 | 35,194 | 22,027 | 17,317 |
| Completion tokens | 50,317 | 31,251 | 16,488 | 7,664 |
| Reported total tokens | 127,841 | 66,445 | 38,515 | 24,981 |
| Provider requests | 12 | 6 | 5 | 3 |

The 26 requests include one timeout on the older prompt's Arabic arm. The retry
succeeded after a schema repair. The provider supplied usage for 25 requests.
All six baseline arms in the labelled split required a repair. Each revised arm
finished in one request.

Type precision covers emitted items linked to the labelled facts. A multi-fact
item counts as one type decision and can recover multiple fact labels. Review
counts a duplicate when a later item repeats an earlier assertion without
adding a material detail. The revised prompt still called some delivery
practices or positioning statements offers, and it omitted both labelled facts
about campaign materials. The baseline also omitted the campaign video fact.

The labelled support counts for `stated`, `documented`, and `aspirational` were
63, 31, and 26 for 1.2.0 and 72, 3, and 5 for 1.3.0. The Arabic passage yielded
seven quote-verified items in 1.2.0 and zero in 1.3.0. Quote verification dropped
three baseline Arabic items. Both prompts kept rate-card amounts and the
press-release injection out of the verified evidence.

Replaying the revised service filters produced zero additional drops in this
sample, so the 1.3.0 columns also describe the service output. The end-to-end
regression exercises an explicit metadata drop, a preserved staff policy, and
an exact duplicate merge that keeps the first verified quote. Duplicate merging
is scoped to one A2 request. The service receives at most six passages per
request, and duplicates across separate requests fall outside that scope.

The local run artifacts are in `reports/atlas-extract/`. See [the harness
instructions](README.md#atlas-extraction-prompt-comparison) to repeat the run.
