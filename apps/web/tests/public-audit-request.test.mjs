import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

const code = ts.transpileModule(fs.readFileSync(new URL('../src/lib/public-audit-request.ts', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
function client(fetch) {
  const timers = new Map();
  let sequence = 0;
  const exports = {};
  vm.runInNewContext(code, { exports, fetch, AbortController, DOMException,
    setTimeout: (callback, ms) => { const id = ++sequence; timers.set(id, { callback, ms }); return id; },
    clearTimeout: (id) => timers.delete(id),
  });
  return { ...exports, timers, expire: () => [...timers.values()].forEach(({ callback }) => callback()) };
}
const deferred = () => { let resolve; const promise = new Promise((r) => { resolve = r; }); return { promise, resolve }; };

test('the recovery deadline covers missing response headers and a stalled JSON body', async () => {
  for (const stage of ['headers', 'body']) {
    const pending = deferred();
    let signal;
    const api = client(async (_, options) => {
      signal = options.signal;
      return stage === 'headers' ? pending.promise : { json: () => pending.promise };
    });
    const request = api.requestPublicAuditJson('/synthetic');
    const rejected = assert.rejects(request, /response took too long/);
    assert.equal([...api.timers.values()][0].ms, 90_000);
    api.expire();
    await rejected;
    assert.equal(signal.aborted, true);
    assert.equal(api.timers.size, 0);
  }
});

test('cancel releases a request even when fetch ignores abort, and retry succeeds', async () => {
  let pending = true;
  const api = client(async () => pending ? new Promise(() => {}) : new Response('{"ok":true}'));
  const controller = new AbortController();
  const request = api.requestPublicAuditJson('/synthetic', {}, controller.signal);
  const rejected = assert.rejects(request, { name: 'AbortError' });
  controller.abort();
  await rejected;
  assert.equal(api.timers.size, 0);
  pending = false;
  const { payload } = await api.requestPublicAuditJson('/synthetic');
  assert.equal(payload.ok, true);
  assert.equal(api.timers.size, 0);
});

test('HTTP and malformed JSON errors reach the component without leaking timers', async () => {
  const api = client(async () => new Response('unavailable', { status: 503 }));
  const { response, payload } = await api.requestPublicAuditJson('/synthetic');
  assert.equal(response.status, 503);
  assert.equal(payload, null);
  assert.equal(api.timers.size, 0);
});
