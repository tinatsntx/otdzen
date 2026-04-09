# OTDZEN Codex Review Plan

## Scope

This review answers one question:

> What is OTDZEN missing that would make it 1000x better as a product, as a system, and as a defensible business?

The user explicitly asked for ship-ready output, so this review is paired with a safe production pass:

- write evidence-backed review artifacts
- fold in any concrete, low-risk fixes discovered during review
- run broad validation
- commit, push, and verify production deploys

## Review Method

### 1. Map the repo and runtime

Primary files inspected:

- `README.md`
- `.env.example`
- `render.yaml`
- `package.json`
- `requirements.txt`
- `packages/db/models.py`
- `packages/schemas/core.py`
- `services/api/main.py`
- `services/api/security.py`
- `services/pricing/intelligence.py`
- `services/pricing/clean_otd.py`
- `services/evaluation/benchmarking.py`
- `services/orchestrator/sourcing.py`
- `services/orchestrator/inventory.py`
- `services/orchestrator/dealer_discovery.py`
- `services/ingest/parser.py`
- `services/ingest/artifacts.py`
- `services/messaging/adapter.py`
- `services/messaging/sms_bridge.py`
- `services/messaging/twilio_gateway.py`
- `services/messaging/webchat_discovery/runner.py`
- `services/policy/middleware.py`
- `apps/worker/main.py`
- `apps/web/src/app/page.tsx`
- `apps/web/src/app/auth/page.tsx`
- `apps/web/src/app/access/page.tsx`
- `apps/web/src/app/requests/new/page.tsx`
- `apps/web/src/app/app/page.tsx`
- `apps/web/src/app/app/compare/page.tsx`
- `apps/web/src/app/app/requests/[id]/page.tsx`
- `services/billing/membership.py`

### 2. Validate public production assumptions

Live checks already performed during review:

- `https://otdzen.app/` returns `200`
- `https://api.otdzen.app/health` returns `200`
- `https://otdzen.app/requests/new` redirects to buyer auth
- `https://otdzen.app/access?next=%2Fapp` shows operator login
- `https://otdzen.com` and `https://api.otdzen.com/health` do not currently resolve from this machine

That last point matters because several repo docs/config values still assume the `.com` API host is live.

### 3. Review against the requested hypotheses

Each major product/system domain is classified as:

- Present
- Partial
- Missing
- Unclear

The core judgments are captured in `findings.md`.

## Commands Run So Far

Repo discovery:

```powershell
git status -sb
git branch --show-current
git ls-files
```

Targeted evidence gathering:

```powershell
Get-Content README.md
Get-Content .env.example
Get-Content render.yaml
Get-Content packages/db/models.py
Get-Content services/api/main.py
Get-Content services/messaging/twilio_gateway.py
Get-Content services/messaging/webchat_discovery/runner.py
```

Targeted searches over tracked source:

```powershell
git ls-files '*.py' '*.ts' '*.tsx' '*.md'
Select-String -Pattern 'contract|paperwork|lease|apr|closing'
Select-String -Pattern 'stripe|mixpanel|posthog|segment|analytics|billing'
```

Public host checks:

```powershell
python - <<'PY'
import requests
...
PY
```

## Expected Validation Before Shipping

- `pnpm --dir apps/web exec tsc --noEmit`
- `.\.venv\Scripts\python.exe -m pytest -q`
- health checks against deployed web/api after push
- Render deploy verification for `otdzen-web`, `otdzen-api`, and `otdzen-worker`

## Initial Ship Notes

One concrete repo fix already identified during review:

- Twilio webhook defaults still point to `https://api.otdzen.com`, but the reachable production API host is currently `https://api.otdzen.app`.

That mismatch should be corrected in repo config/docs so future deploys do not drift back to a dead webhook base URL.
