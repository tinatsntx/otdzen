import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

function loadRoute({ sessionVersion = 2, cookie = 'synthetic.signed-token', backendStatus = 200 } = {}) {
  const source = fs.readFileSync(new URL('../src/app/api/operator-session/route.ts', import.meta.url), 'utf8');
  const calls = [];
  const session = { email: 'operator@example.com', name: 'Operator', role: 'operator', sessionVersion };
  class NextResponse extends Response {
    cookies = { values: [], set: (...args) => this.cookies.values.push(args) };
    static json(body, init) { return new NextResponse(JSON.stringify(body), init); }
  }
  const imports = {
    'next/server': { NextResponse },
    '@/lib/operator-auth': {
      OPERATOR_SESSION_COOKIE: 'operator',
      getOperatorSession: async (token) => token === cookie && cookie ? session : null,
      isOperatorAuthEnabled: () => true,
      usesPasswordOperatorLogin: () => true,
      sanitizeNextPath: (path) => path,
      createOperatorSessionToken: async () => 'new.signed-token',
    },
  };
  const exports = {};
  vm.runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText, {
    exports, require: (name) => { assert.ok(name in imports); return imports[name]; },
    Response, Headers, URL, console: { error() {} },
    process: { env: { OTDZEN_API_INTERNAL_KEY: 'synthetic-internal-key' } },
    fetch: async (url, options) => {
      calls.push({ url, headers: new Headers(options.headers), body: JSON.parse(options.body) });
      return new Response('{}', { status: backendStatus });
    },
  });
  const request = {
    headers: new Headers({ 'x-otdzen-operator-email': 'forged@example.com' }),
    cookies: { get: () => cookie ? { value: cookie } : undefined },
  };
  return { route: exports, calls, request };
}

for (const sessionVersion of [0, 2]) {
  test(`operator logout forwards validated identity and original token (version ${sessionVersion})`, async () => {
    const { route, calls, request } = loadRoute({ sessionVersion });
    const response = await route.DELETE(request);
    assert.equal(response.status, 200);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].headers.get('x-otdzen-operator-token'), 'synthetic.signed-token');
    assert.equal(calls[0].headers.get('x-otdzen-operator-email'), 'operator@example.com');
    assert.equal(calls[0].headers.get('x-otdzen-operator-role'), 'operator');
    assert.equal(calls[0].headers.get('x-otdzen-internal-key'), 'synthetic-internal-key');
    assert.equal(calls[0].headers.get('x-otdzen-operator-session-version'), sessionVersion ? '2' : null);
    assert.equal(calls[0].body.email, 'operator@example.com');
    assert.equal(response.cookies.values[0][0].maxAge, 0);
  });
}

test('logout retains the browser session when backend revocation fails', async () => {
  const { route, request } = loadRoute({ backendStatus: 403 });
  const response = await route.DELETE(request);
  assert.equal(response.status, 503);
  assert.equal(response.cookies.values.length, 0);
});

test('logout without a validated cookie makes no backend revocation request', async () => {
  const { route, calls, request } = loadRoute({ cookie: null });
  const response = await route.DELETE(request);
  assert.equal(response.status, 200);
  assert.equal(calls.length, 0);
});
