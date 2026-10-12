import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const panel = fs.readFileSync(new URL('../src/components/AutopilotReadinessPanel.tsx', import.meta.url), 'utf8');

test('Autopilot payment panel distinguishes queued and completed refunds', () => {
  assert.match(panel, /refundPending\s*=\s*payment\.payment_hold_reason\s*===\s*"pilot_refund_queued"/);
  assert.match(panel, /refunded\s*=\s*payment\.status\s*===\s*"refunded"/);
  assert.match(panel, /refundPending\s*\?\s*"Refund in progress"\s*:\s*refunded\s*\?\s*"Refunded"/);
  assert.match(panel, /!settled\s*\?\s*\(/);
  assert.match(panel, /expiryReview\s*=\s*payment\.payment_hold_reason\s*===\s*"checkout_expiration_requires_review"/);
});
