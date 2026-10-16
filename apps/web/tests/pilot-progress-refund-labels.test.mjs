import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const panel = fs.readFileSync(new URL('../src/components/PilotProgressPanel.tsx', import.meta.url), 'utf8');

test('pilot progress uses one buyer-facing refund label with review and in-progress precedence', () => {
  const source = panel.match(/function refundLabel\(status: string\): string \{[\s\S]*?\n\}/)?.[0];
  assert.ok(source);
  assert.match(source, /status\.split\(","\)/);
  const refundLabel = new Function(`${source.replace('status: string', 'status').replace('): string', ')')}; return refundLabel;`)();
  assert.equal(refundLabel('review_required, pending, succeeded'), 'Under review');
  for (const status of ['pending', 'processing', 'sending', 'reconciling']) {
    assert.equal(refundLabel(`succeeded, ${status}`), 'Refund in progress');
  }
  assert.equal(refundLabel('succeeded'), 'Refunded');
  assert.equal(refundLabel('pending, succeeded'), 'Refund in progress');
  assert.match(panel, /<strong>Refund:<\/strong>\s*\{refundLabel\(engagement\.refund_status\)\}/);
});
