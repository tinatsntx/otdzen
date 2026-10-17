import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';
import * as React from 'react';
import * as jsxRuntime from 'react/jsx-runtime';
import { renderToStaticMarkup } from 'react-dom/server';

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

async function renderOperations(report, { cursor, status } = {}) {
  const source = fs.readFileSync(new URL('../src/app/app/admin/pilot/page.tsx', import.meta.url), 'utf8');
  const exports = {};
  const calls = [];
  class ApiRequestError extends Error {
    constructor(status) { super('API error'); this.status = status; }
  }
  const imports = {
    'react/jsx-runtime': jsxRuntime,
    'next/link': { default: ({ children, href }) => React.createElement('a', { href }, children) },
    '@/lib/server-api': {
      ApiRequestError,
      fetchApiJsonStrict: async (path) => {
        calls.push(path);
        if (status) throw new ApiRequestError(status);
        return path.includes('refund-recording-failures') ? report : { launch_blockers: [], engagements: [] };
      },
    },
  };
  vm.runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
  }).outputText, { exports, require: (name) => {
    assert.ok(name in imports, 'Unexpected dependency: ' + name);
    return imports[name];
  }});
  const html = renderToStaticMarkup(await exports.default({ searchParams: Promise.resolve({ before_refund_event_id: cursor }) }));
  return { html, calls };
}

test('pilot operator report shows permanent recording failures without an engagement', async () => {
  const { html, calls } = await renderOperations({ events: [{ audit_event_id: 42, payment_id: '800',
    buyer_id: 1, activation_request_id: 900, recording_reason: 'engagement_missing',
    webhook_event_id: 'evt_report', created_at: '2026-10-17T00:00:00' }], next_before_id: 42 });
  assert.deepEqual(calls, ['/api/pilot/operator/exceptions', '/api/pilot/operator/refund-recording-failures']);
  for (const text of ['Refund recording exceptions', 'Stripe confirmed these refunds', 'historical audit events',
    'Payment 800', 'Audit event 42', 'Buyer: 1', 'Activation request: 900', 'engagement_missing',
    'evt_report', '2026-10-17T00:00:00', 'No pilot engagements.']) assert.ok(html.includes(text), text);
  assert.match(html, /href="\/app\/admin\/pilot\?before_refund_event_id=42"/);
  assert.doesNotMatch(html, /<button|<form/);
});

test('pilot operator report supports history, empty state, escaped text and nullable references', async () => {
  const { html, calls } = await renderOperations({ events: [], next_before_id: null }, { cursor: '42' });
  assert.equal(calls[1], '/api/pilot/operator/refund-recording-failures?before_id=42');
  assert.match(html, /No refund recording exceptions in this report/);
  assert.match(html, /Latest refund events/);
  assert.doesNotMatch(html, /Older refund events/);
  const nullable = await renderOperations({ events: [{ audit_event_id: 1, payment_id: '800',
    recording_reason: '<script>alert(1)</script>' }], next_before_id: null }, { cursor: 'bad&limit=1000' });
  assert.equal(nullable.calls[1], '/api/pilot/operator/refund-recording-failures');
  assert.match(nullable.html, /Buyer: Unknown/);
  assert.match(nullable.html, /Webhook event: Unknown/);
  assert.match(nullable.html, /&lt;script&gt;/);
  assert.doesNotMatch(nullable.html, /<script>/);
});

test('pilot operations requires authentication and propagates report failures', async () => {
  for (const status of [401, 403]) {
    const { html } = await renderOperations(null, { status });
    assert.match(html, /Operator authentication is required/);
    assert.doesNotMatch(html, /No refund recording exceptions/);
  }
  await assert.rejects(renderOperations(null, { status: 500 }), /API error/);
});
