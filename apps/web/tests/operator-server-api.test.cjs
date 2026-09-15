const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

function loadServerApi(operatorSession) {
  const source = fs.readFileSync(path.join(__dirname, '../src/lib/server-api.ts'), 'utf8');
  const calls = [];
  const exports = {};
  const imports = {
    'server-only': {},
    'next/headers': { cookies: async () => ({ get: () => ({ value: 'synthetic.signed-token' }) }) },
    react: { cache: (fn) => fn },
    '@/lib/api': { getApiUrl: (route) => 'https://acceptance.example.test' + route },
    '@/lib/buyer-auth': { BUYER_SESSION_COOKIE: 'buyer', getBuyerSession: async () => null },
    '@/lib/operator-auth': { OPERATOR_SESSION_COOKIE: 'operator', getOperatorSession: async () => operatorSession },
  };
  vm.runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, {
    exports, require: (name) => {
      assert.ok(name in imports, 'Unexpected dependency: ' + name);
      return imports[name];
    },
    Headers, AbortSignal, console, process: { env: { OTDZEN_API_INTERNAL_KEY: 'synthetic-internal-key' } },
    fetch: async (url, options) => {
      calls.push({ url, headers: new Headers(options.headers) });
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    },
  });
  return { api: exports, calls };
}

test('server-rendered operator requests forward the validated signed token', async () => {
  const { api, calls } = loadServerApi({ email: 'operator@example.test', name: 'Synthetic', role: 'admin', sessionVersion: 1 });
  await api.fetchApiJsonStrict('/api/requests');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].headers.get('x-otdzen-operator-token'), 'synthetic.signed-token');
  assert.equal(calls[0].headers.get('x-otdzen-operator-email'), 'operator@example.test');
  assert.equal(calls[0].headers.get('x-otdzen-operator-session-version'), '1');
});

test('an unvalidated operator cookie supplies no operator credentials', async () => {
  const { api, calls } = loadServerApi(null);
  await api.fetchApiJsonStrict('/api/requests');
  assert.equal(calls[0].headers.has('x-otdzen-operator-token'), false);
  assert.equal(calls[0].headers.has('x-otdzen-operator-email'), false);
});
