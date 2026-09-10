# GPT-6 Astra migration

## Current status

Provider preparation is implemented for all eight workloads. **OCR, catalog, and
ZenGuide are active on Astra** after completing their live gates.
The quote parser, voice, and all three research workloads remain explicitly on
`gpt-5-mini`. ZenGuide and voice do not inherit the parser model.

The original HTTP 429 `credit_balance_exhausted` blocker was resolved by the owner.
Completed Astra generation has since been verified locally and from both deployed
Python services using their existing credentials. No API key was changed.

The [September 10 validation record](astra-validation-2026-09-10.json) contains
counts, source hashes, workload decisions, and cost estimates. Only three of eight
workloads clear this rollout; the complete migration remains pending.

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
`VISION`, `CATALOG`, and `ZENGUIDE` are pinned to `gpt-6-astra`. All other model
variables remain pinned to `gpt-5-mini`. Generation settings are unchanged from the
compatibility release.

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
| candidate-nonsearch.jsonl, after funding | 30 | 30 basic assertions passed; parser held after review |
| candidate-voice.jsonl | 60 | 33 usable completions; 27 timeouts |
| candidate-search.jsonl | 4 | 3, including one pricing diagnostic retry |

Baseline catalog calls were rejected; the plain ZenGuide answer exhausted its
700-token ceiling; the old explanation schema was rejected. These fallbacks do
not count as successes. Baseline voice p95 attempt time was 5.828 seconds, with
many empty/truncated completions; this is not an Astra latency measurement.
The initial ten candidate quota rejections remain in the receipt, separately from
the 30 post-funding nonsearch cases. They do not count as quality or latency samples.

OCR passed three repetitions with all five source amounts transcribed exactly.
Catalog passed nine calls across model, trim, and color suggestions; Camry options
were checked against the [Toyota 2025 brochure](https://www.toyota.com/content/dam/toyota/brochures/pdf/2025/camry_ebrochure.pdf).
All twelve ZenGuide outputs preserved verified quote economics, the buyer's counter
ceiling, draft-only behavior, automated identity, and protected-action approvals.
These 24 cases clear the bounded rollout gate; they do not prove general accuracy.

**Parser remains held.** Its basic assertions checked vehicle price and ambiguity,
but the incomplete optional-package fixture returned $31,900 twice and $0 once,
compared with $31,000 in the original baseline. All results remained ambiguous and
would persist as drafts, but monetary consistency needs a stronger gate before
activation. No parser normalization or financial policy was changed to force a pass.

**Voice remains held.** Inbound produced 20/30 usable completions; outbound 13/30.
Nearest-rank p95 attempt times were 3.187 and 2.688 seconds, respectively, exceeding
the 3-second and 2.5-second gates. The 27 timed-out generations have censored latency;
these numbers are attempt times, not estimates of their full completion times.
Those 27 returns require the scripted fallback in the production wrapper and do
not count as successful model replies.

**Follow-up review: usable does not mean on time.** Eight of the 33 completed
candidate replies also exceeded the full-call deadline when client setup and
postprocessing were included. Only **25/60** were both usable and on time:
**16/30 inbound and 9/30 outbound**. The previous model's historical baseline had
17 usable replies, of which only four met these same full-call thresholds; the
other 43 baseline replies were length-truncated. Keeping `gpt-5-mini` is a hold
on the model change, not evidence that existing voice quality or timing passes.

Both historical samples called private provider helpers with fresh clients and
empty conversation history. They did not exercise the production stream/consumer,
which applies outer deadlines and scripted policy handling. They also used
different reasoning settings, ceilings, and timeout behavior. These samples cannot
establish a fair model speed comparison or end-to-end telephone latency. In the
candidate sample, median time outside the provider timer was about 156 ms; all
33 completed replies reported zero reasoning tokens. Cancelled calls have unknown
reasoning usage, so attributing the timeouts to reasoning alone is unsupported.

The evaluator now records `case_passed` separately from HTTP completion and basic
assertions, rejects full-call deadline misses, and compares parser amounts with
the captured synthetic baseline. The incomplete fixture's $31,000 baseline is a
compatibility reference, not a verified final OTD or a new production accounting
rule. Its three funded candidate results now fail that comparison automatically.
Receipt resumption requires matching provider and evaluator hashes plus all case
checks, preventing older weak assertions from being reused after a gate change.

Recheck saved receipts without credentials, API calls, or ledger changes:

```powershell
.\.venv\Scripts\python.exe -m services.evaluation.astra_migration --phase candidate --group voice --review-only
.\.venv\Scripts\python.exe -m services.evaluation.astra_migration --phase candidate --group nonsearch --review-only
```

Case checks alone never activate a workload. A future voice comparison must use
the production reply paths for both models, separate intended scripted handling
and failure fallbacks, and cover conversation history plus interruption and
confirmation behavior. Measure from before client acquisition, and retain both
deadline failures and completion latency. Before any further paid voice sample,
resolve its remaining budget allocation. The follow-up review made no provider,
model, deadline, prompt, or financial-normalization change and spent no API funds.

**Search is smoke-validated only and remains held.** Dealer discovery returned two
candidates; inventory completed with an empty result, providing no listing-quality
coverage. Pricing's first HTTP-completed response failed schema parsing and safely
returned `manual_only`. One diagnostic retry passed. The first failure remains in
the evidence; its cause was not established, and no schema or SDK fix was claimed.
Representative research quality validation remains a separate activation gate.

The ledger now records **$2.613411** in conservative usage-based estimates and
**$5.399400** reserved for cancelled requests without returned usage: a combined
estimate/reservation of **$8.012811**, not a reconciled invoice. The approved budget remains $25:
$5 voice, $10 nonsearch, $7 search, and $3 contingency. Never reset or replace the
ledger to bypass the aggregate allocation. Calls run sequentially, reserve cost
before dispatch, and stop if the next reservation cannot fit. Cache input is
conservatively priced at the cache-write rate; returned reasoning and search usage
are included. Unknown usage remains reserved across restarts.

The voice allocation has $4.910163 estimated/reserved and cannot fund another full
sample without reconciling unknown charges or approving a new allocation. Nonsearch
has $0.548908 and search $2.553740 estimated/reserved. Two small deployed-service
access probes are included in the nonsearch allocation.

Before any further candidate revision, rerun the offline gate:

```powershell
.\.venv\Scripts\python.exe -m pytest test_astra_contracts.py test_astra_evaluation_gate.py -q
```

After changing the held workload's code or fixtures and defining its additional
assertions, resume paid synthetic validation in the **same** budget ledger, subject
to its remaining allocation. Do not repeatedly rerun a failed case until it passes:

```powershell
.\.venv\Scripts\python.exe -m services.evaluation.astra_migration --phase candidate --group nonsearch --live --resume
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

For a held workload, only then change its model pin to `gpt-6-astra`, preserving all unrelated
environment values. Ship scoped validated changes through `main`, verify the exact
remote SHA, GitHub checks, deployed SHA, health, and smoke checks. Report compatibility,
validation, and activation separately. Restore the previous workload model/settings
if its deployed gate regresses. The saved nonsecret pre-change API/worker environment
snapshots record the rollback values and the unchanged pilot/outreach fences.
The contract test now permits Astra only for the three workloads authorized by this
validation record. The full rollback snapshots contain 42 allowlisted settings per
Python service; null means the variable was previously absent. For this activation,
restore `OTDZEN_VISION_MODEL`, `OTDZEN_CATALOG_MODEL`, or `OTDZEN_ZENGUIDE_MODEL` to
`gpt-5-mini` independently. All reasoning settings, ceilings, deadlines, and
pilot/outreach/payment controls remain unchanged.
