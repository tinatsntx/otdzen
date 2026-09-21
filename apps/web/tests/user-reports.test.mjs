import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

const source = fs.readFileSync(new URL('../src/lib/user-reports.ts', import.meta.url), 'utf8');
const exports = {};
vm.runInNewContext(ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText, { exports });
const { reportValidationError, readScreenshot, MAX_SCREENSHOT_BYTES } = exports;
const screenshot = { contentType: 'image/png', base64: 'mock-image-bytes' };

test('a screenshot, route and version are required; the note is optional', () => {
  assert.equal(reportValidationError('/app/account', 'dev-17.18', screenshot, ''), null);
  for (const route of ['', ' ', '//example.com', '/app?token=secret', '/app#secret', '/app\\other', '/app\n']) {
    assert.ok(reportValidationError(route, 'dev-17.18', screenshot, ''), route);
  }
  for (const version of ['', ' ', 'untrusted\nversion']) {
    assert.ok(reportValidationError('/app', version, screenshot, ''), version);
  }
  assert.ok(reportValidationError('/app', 'dev-17.18', null, ''));
  assert.ok(reportValidationError('/app', 'dev-17.18', screenshot, 'x'.repeat(1001)));
});

test('invalid or oversized attachments are rejected before reading', async () => {
  for (const file of [new Blob(['<svg/>'], { type: 'image/svg+xml' }), new Blob([], { type: 'image/png' }),
    new Blob([new Uint8Array(MAX_SCREENSHOT_BYTES + 1)], { type: 'image/png' })]) {
    await assert.rejects(readScreenshot(file), /PNG or JPEG screenshot up to 4 MiB/);
  }
});

function proxyHarness({ enabled = 'true', signedIn = true, fail = false } = {}) {
  const proxySource = fs.readFileSync(new URL('../src/app/api/user-reports/route.ts', import.meta.url), 'utf8');
  const proxy = {};
  const calls = [];
  const imports = {
    '@/lib/api-proxy': {
      getUpstreamBaseUrl: () => 'http://api.internal',
      buildUpstreamHeaders: async () => new Headers(signedIn ? { 'x-otdzen-buyer-id': '1', 'content-type': 'application/json' } : {}),
    },
    '@/lib/user-reports': exports,
  };
  vm.runInNewContext(ts.transpileModule(proxySource, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, {
    exports: proxy, require: (name) => {
      assert.ok(name in imports, 'Unexpected dependency: ' + name);
      return imports[name];
    },
    process: { env: { OTDZEN_USER_REPORTS_ENABLED: enabled, OTDZEN_APP_URL: 'https://otdzen.example' } },
    Response, Headers, URL, Buffer, AbortSignal,
    fetch: async (url, options) => {
      calls.push({ url, options });
      if (fail) throw new Error('private-upstream-error');
      return Response.json({ reportId: 'test-report', status: 'submitted' }, { status: 201, headers: { 'retry-after': '30' } });
    },
  });
  return { proxy, calls };
}

function request({ origin = 'https://otdzen.example', body = '{"note":"keep me"}', key = 'test-key' } = {}) {
  return Object.assign(new Request('http://internal-web:3000/api/user-reports', {
    method: 'POST', headers: { origin, 'idempotency-key': key }, body,
  }), { nextUrl: new URL('http://internal-web:3000/api/user-reports') });
}

test('the proxy preserves the key/body and trusts the configured external origin', async () => {
  const { proxy, calls } = proxyHarness();
  const response = await proxy.POST(request());
  assert.equal(response.status, 201);
  assert.equal(response.headers.get('cache-control'), 'no-store');
  assert.equal(response.headers.get('retry-after'), '30');
  assert.equal(calls[0].options.headers.get('idempotency-key'), 'test-key');
  assert.equal(calls[0].options.body.toString(), '{"note":"keep me"}');
  assert.equal(String(calls[0].url), 'http://api.internal/api/user-reports');
});

test('the proxy rejects disabled, unsigned, cross-origin and oversized submissions', async () => {
  for (const [options, input, status] of [
    [{ enabled: 'false' }, {}, 404], [{ signedIn: false }, {}, 401],
    [{}, { origin: 'https://evil.example' }, 403],
    [{}, { body: 'x'.repeat(exports.MAX_REPORT_BODY_BYTES + 1) }, 413],
  ]) {
    const { proxy, calls } = proxyHarness(options);
    assert.equal((await proxy.POST(request(input))).status, status);
    assert.equal(calls.length, 0);
  }
});

test('a lost upstream response preserves an ambiguous delivery state without leaking errors', async () => {
  const { proxy } = proxyHarness({ fail: true });
  const response = await proxy.POST(request());
  assert.equal(response.status, 503);
  const result = await response.json();
  assert.equal(result.detail.code, 'delivery_pending');
  assert.ok(!JSON.stringify(result).includes('private-upstream-error'));
});
