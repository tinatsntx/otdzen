Build a minimal, buyer-scoped ZenGuide context snapshot.

Rules:
- Include only records the authenticated buyer is authorized to see.
- Prefer structured fields and source record refs over raw text.
- Do not include secrets, provider credentials, auth tokens, raw uploads, or unrelated buyer data.
- Summarize what is known, what is missing, and the next safe action.
- Supported contexts: dashboard, vehicle_request, upload, quote, leaderboard, conversation, approval_gate, close_readiness, support.
