import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const panel = fs.readFileSync(new URL('../src/components/PilotProgressPanel.tsx', import.meta.url), 'utf8');

test('pilot progress shows buyer-facing labels for refund states', () => {
  assert.match(panel, /succeeded:\s*"Refunded"/);
  for (const status of ['pending', 'processing', 'sending', 'reconciling']) {
    assert.match(panel, new RegExp(`${status}:\\s*"Refund in progress"`));
  }
  assert.match(panel, /review_required:\s*"Under review"/);
  assert.match(panel, /<strong>Refund:<\/strong>\s*\{refundLabel\(engagement\.refund_status\)\}/);
});
