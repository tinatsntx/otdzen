# GPT-6 Astra migration

## Current status

Provider compatibility is implemented for all eight workloads. **Every model
cutover remains held**, with explicit `gpt-5-mini` pins in the API and worker
configuration. ZenGuide and voice no longer inherit the parser model.

The project credential can retrieve `gpt-6-astra` model metadata, but generation
was rejected with HTTP 429, error type `insufficient_quota`, and code
`credit_balance_exhausted` on September 10, 2026 (UTC). Model-list access does not
establish generation access. Further live attempts stopped; replenishing API
billing and rerunning the live gate are prerequisites to activation.

No dependency, public HTTP schema, database schema, buyer-approval, pilot,
outreach-authority, payment, inventory-domain, or radius-policy change is part of
this migration. The SDK remains `openai==2.28.0`.

## Provider behavior

The parser and three catalog suggestion calls use native Responses structured
outputs. Other research and structured ZenGuide calls retain Responses; plain
answers, image OCR, and voice retain tool-free Chat Completions. Calls use Standard
processing, `store=False`, and application-managed context.

The shared runtime checks completion status and refusals **before** invoking the
pinned SDK's raw-response parser. Incomplete output is never accepted as extracted
data. Chat length truncation is also rejected. ZenGuide's generated fee-flags field
was removed from its private response schema: those generated flags were already
discarded, and their arbitrary metadata made the strict schema invalid. Public
fee flags continue to come exclusively from deterministic, verified records.

The runtime disables SDK retries and permits at most one transient retry within
the workload deadline. It honors `Retry-After`, never retries rejected parameters,
access errors, exhausted quota, refusals, or truncation, and never retries voice.
Catalog retains its maximum of two 20-second attempts. Missing/failed model output
continues to use the existing heuristic, deterministic, scripted, or manual path.

`ai_call` logs contain only workload/model, error class/status/allowlisted code,
request ID, timing, numeric usage, attempt count, and fallback reason. Successful
empty catalog/research results are `success_empty`, distinct from provider failure.
Provider exception messages, prompts, images, transcripts, and keys are omitted.

Inbound voice now enforces its first-reply timeout and bounds the complete relay
consumer. Generation remains buffered before speech chunking. Cancellation,
scripted fallback, handoff, opt-outs, and confirmed-email behavior are preserved.
OCR has a total caller deadline; an already-dispatched provider request can still
finish or incur charges after cancellation, so benchmark accounting retains a
reservation for unknown usage.

## Configuration

Each `OTDZEN_<NAME>_MODEL` is independent: `PARSER`, `VISION`, `CATALOG`, `ZENGUIDE`,
`PRICING_GUIDANCE`, `DEALER_DISCOVERY`, `DEALER_INVENTORY`, and `VOICE_AGENT`.
All are explicitly pinned to the previous model until their release gate passes.

For the following prefixes, settings are named
`OTDZEN_<PREFIX>_REASONING_EFFORT`, `OTDZEN_<PREFIX>_MAX_OUTPUT_TOKENS`, and
`OTDZEN_<PREFIX>_TIMEOUT_SECONDS`:

| Prefix | Effort | Reasoning plus output tokens | Total seconds |
|---|---|---:|---:|
| PARSER | low | 8192 | 20 |
| VISION | low | 8192 | 30 |
| CATALOG | low | 4096 | 40 |
| ZENGUIDE_ANSWER | low | 8192 | 30 |
| ZENGUIDE_STRUCTURED | medium | 25000 | 60 |
| PRICING_GUIDANCE | medium | 25000 | 60 |
| DEALER_DISCOVERY | medium | 25000 | 60 |
| DEALER_INVENTORY | medium | 25000 | 60 |

Catalog additionally honors `OTDZEN_CATALOG_LLM_TIMEOUT_SECONDS=20` per attempt.
Voice uses `OTDZEN_VOICE_REASONING_EFFORT=low` and the existing
`VOICE_AGENT_MAX_COMPLETION_TOKENS`, `VOICE_AGENT_REPLY_TIMEOUT_MS`,
`VOICE_FIRST_TOKEN_TIMEOUT_MS`, and `VOICE_TOTAL_REPLY_TIMEOUT_MS` settings.
The deployed voice ceiling stays at 384 with its held legacy model. A candidate
Astra run uses 1024 tokens, outbound 2500 ms, inbound first reply 3000 ms, and
inbound total 15000 ms. Changing only the model does not clear the voice gate.

These are experimental ceilings, not quality guarantees. OpenAI recommends an
initial 25,000-token reasoning/output buffer for experiments; narrower extraction
workloads start at low effort and must demonstrate complete output within their
smaller limits. See [migration requirements](https://developers.openai.com/api/docs/guides/latest-model#gpt-6-astra-update-api-and-model-parameters),
[reasoning budgets](https://developers.openai.com/api/docs/guides/reasoning#allocating-space-for-reasoning),
and [API prices](https://developers.openai.com/api/docs/pricing).

## Validation and receipts

`test_astra_contracts.py` is a required CI gate. It exercises the actual pinned SDK
against `httpx.MockTransport` for all 14 request shapes, including strict schemas,
image inputs, search tools, generation settings, error handling, cancellation,
retry bounds, provider completion, and privacy-safe diagnostics. Parser routing
tests prove both ambiguous-quote LLM entry and high-confidence heuristic bypass.
The regular Python suite and golden evaluations remain separate regression gates;
their success does not establish real-model accuracy.

Local release checks passed: 875 Python tests with one skip, including 40 migration
contract cases; launch-pricing regression; quote and Closing Shield golden
evaluations; the seven operational CI harnesses; and web lint/build. An initial
Windows Alembic subprocess crash passed both its isolated rerun and the complete
suite rerun. Web lint retains an existing navigation warning. These results validate
the compatibility code, not Astra quality or latency.

The pre-change baseline was captured from an archived `179a2ab` source tree before
the providers were edited. Local receipts are in `output/astra-migration/`:

| Receipt | Cases | Actual model completions passing assertions |
|---|---:|---:|
| baseline-nonsearch.jsonl | 10 | 5 |
| baseline-voice.jsonl | 60 | 17 |
| baseline-search.jsonl | 3 | 1 |
| candidate-nonsearch.jsonl | 10 | 0: generation quota exhausted |

Baseline catalog calls were rejected; the plain ZenGuide answer exhausted its
700-token ceiling; the old explanation schema was rejected. These fallbacks do
not count as successes. Baseline voice p95 attempt time was 5.828 seconds, with
many empty/truncated completions; this is not an Astra latency measurement.
Candidate voice and search were not attempted after the billing blocker was
confirmed. Search remains smoke-only and cannot establish general research quality.

The ledger records approximately $0.098 in conservative usage-based estimates and
$0.642 reserved for two baseline searches cancelled without returned usage: a
combined estimate/reservation of **$0.740023**, not a reconciled invoice. Astra's
rejected requests returned no generation usage. The approved budget remains $25:
$5 voice, $10 nonsearch, $7 search, and $3 contingency. Never reset or replace the
ledger to bypass the aggregate allocation. Calls run sequentially, reserve cost
before dispatch, and stop if the next reservation cannot fit. Cache input is
conservatively priced at the cache-write rate; returned reasoning and search usage
are included. Unknown usage remains reserved across restarts.

After the billing blocker is resolved, first rerun the offline gate:

```powershell
.\.venv\Scripts\python.exe -m pytest test_astra_contracts.py -q
```

Then explicitly resume paid synthetic validation in the **same** budget ledger:

```powershell
.\.venv\Scripts\python.exe -m services.evaluation.astra_migration --phase candidate --group nonsearch --live --resume
.\.venv\Scripts\python.exe -m services.evaluation.astra_migration --phase candidate --group voice --repetitions 3 --live --resume
.\.venv\Scripts\python.exe -m services.evaluation.astra_migration --phase candidate --group search --live --resume
```

The runner imports provider functions, not API routes or orchestration dispatch,
uses only synthetic buyer/document inputs, and never sends dealer communications.
Only the project API key is loaded; other provider credentials and live database
configuration are excluded. Receipts include source hashes, SDK completion state,
provider events, assertions, timing, usage, and synthetic results for human review.
An assertion satisfied by fallback is explicitly not a model success.

## Activation and rollback

Require complete request-shape coverage, valid outputs, no policy/monetary errors,
and no regression against predefined baseline assertions. Voice also requires
actual generation p95 outbound <=2.5 seconds and inbound first reply <=3 seconds;
scripted fallback cannot satisfy that gate. Hold search cutover until representative
quality validation is available; more paid testing requires a separately approved
budget. Review synthetic natural-language results for unsupported claims before
marking a workload ready.

Only then change the individual model pin to `gpt-6-astra`, preserving all unrelated
environment values. Ship scoped validated changes through `main`, verify the exact
remote SHA, GitHub checks, deployed SHA, health, and smoke checks. Report compatibility,
validation, and activation separately. Restore the previous workload model/settings
if its deployed gate regresses. The saved nonsecret pre-change API/worker environment
snapshots record the rollback values and the unchanged pilot/outreach fences.
Update the test's explicit hold assertions only alongside the evidence authorizing
an individual model cutover. The full rollback snapshots contain 42 allowlisted
settings per Python service; null means the variable was previously absent.
