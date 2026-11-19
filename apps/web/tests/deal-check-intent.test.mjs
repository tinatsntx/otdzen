import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';
import * as jsxRuntime from 'react/jsx-runtime';
import { NextRequest, NextResponse } from 'next/server.js';

const compile = (path) => ts.transpileModule(fs.readFileSync(new URL(path, import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
}).outputText;

class Element {
  constructor(button = null) { this.button = button; }
  closest(selector) {
    assert.equal(selector, 'button');
    return this.button;
  }
}

const intentPath = '/api/public/deal-check-intent';

function apiProxy(fetchUpstream) {
  const exports = {};
  const imports = {
    'next/server': { NextRequest },
    '@/lib/api-proxy': {
      getUpstreamBaseUrl: () => 'http://127.0.0.1:18082',
      buildUpstreamHeaders: async () => new Headers({ 'x-synthetic-auth': 'kept' }),
    },
  };
  vm.runInNewContext(compile('../src/app/api/[...path]/route.ts'), {
    exports, Response, Headers, Uint8Array, URL, fetch: fetchUpstream,
    require: (name) => { assert.ok(name in imports, name); return imports[name]; },
  });
  return (method = 'POST', path = intentPath, options = {}) => {
    const url = new URL(path, 'https://example.test');
    const request = new NextRequest(url, {
      method,
      headers: { 'content-type': 'application/json', ...options.headers },
      body: method === 'GET' ? undefined : ('body' in options ? options.body : '{"source_section":"home_hero"}'),
    });
    return exports[method](request, { params: Promise.resolve({ path: url.pathname.slice('/api/'.length).split('/') }) });
  };
}

for (const status of [204, 200, 404, 429, 503]) {
  test(`intent proxy returns empty 204 without leaking upstream ${status} or its headers/body`, async () => {
    const calls = [];
    const proxy = apiProxy(async (url, options) => {
      calls.push({ url, options });
      return new Response(status === 204 ? null : 'synthetic-private-upstream-body', {
        status,
        headers: { 'content-type': 'text/plain', 'set-cookie': 'synthetic=private', 'retry-after': '123', 'x-private': 'synthetic' },
      });
    });
    const response = await proxy('POST', `${intentPath}?ignored=synthetic`, { headers: {
      cookie: 'synthetic=private', authorization: 'Bearer synthetic', referer: 'https://example.test/private',
      'user-agent': 'synthetic-agent', 'x-otdzen-buyer-id': '123', 'x-forwarded-for': '127.0.0.1',
    } });
    assert.equal(response.status, 204);
    assert.equal(await response.text(), '');
    assert.deepEqual([...response.headers], []);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url.href, `http://127.0.0.1:18082${intentPath}`);
    assert.equal(calls[0].options.method, 'POST');
    assert.equal(calls[0].options.cache, 'no-store');
    assert.deepEqual(Object.fromEntries(calls[0].options.headers), {
      'content-type': 'application/json', 'x-forwarded-for': '127.0.0.1',
    });
    assert.equal(new TextDecoder().decode(calls[0].options.body), '{"source_section":"home_hero"}');
  });
}

test('intent proxy acknowledges a rejected upstream fetch without exposing its error', async () => {
  const proxy = apiProxy(async () => { throw new Error('synthetic-private-network-error'); });
  const response = await proxy();
  assert.equal(response.status, 204);
  assert.equal(await response.text(), '');
  assert.deepEqual([...response.headers], []);
});

test('intent proxy retains JSON-only, body-present and 4 KiB input protections', async () => {
  let upstreamCalls = 0;
  const proxy = apiProxy(async () => { upstreamCalls++; return new Response(null, { status: 204 }); });
  for (const options of [{ headers: { 'content-type': 'text/plain' } }, { body: null }, { body: 'x'.repeat(4097) }]) {
    const response = await proxy('POST', intentPath, options);
    assert.equal(response.status, 204);
    assert.equal(await response.text(), '');
    assert.equal(upstreamCalls, 0, 'invalid input must not reach upstream');
  }
});

test('intent proxy still forwards the complete body at the 4 KiB boundary', async () => {
  let forwarded;
  const proxy = apiProxy(async (_, options) => { forwarded = options.body; return new Response(null, { status: 204 }); });
  const body = JSON.stringify({ synthetic: 'x'.repeat(4080) });
  assert.equal(Buffer.byteLength(body), 4096);
  assert.equal((await proxy('POST', intentPath, { body })).status, 204);
  assert.equal(new TextDecoder().decode(forwarded), body);
});

test('the best-effort response is limited to the exact POST route', async () => {
  let upstreamCalls = 0;
  const proxy = apiProxy(async () => { upstreamCalls++; return new Response(null, { status: 204 }); });
  for (const [method, path] of [['GET', intentPath], ['POST', `${intentPath}/child`], ['POST', `${intentPath}-extra`]]) {
    assert.equal((await proxy(method, path)).status, 404);
    assert.equal(upstreamCalls, 0, 'non-allowlisted method/path must not reach upstream');
  }
});

test('unrelated checkout proxy responses retain their existing status, headers and body', async () => {
  const proxy = apiProxy(async (url, options) => {
    assert.equal(url.pathname, '/api/checkout-sessions');
    assert.equal(options.headers.get('x-synthetic-auth'), 'kept');
    return new Response('{"detail":"synthetic checkout unavailable"}', {
      status: 503, headers: { 'content-type': 'application/json', 'retry-after': '7' },
    });
  });
  const response = await proxy('POST', '/api/checkout-sessions');
  assert.equal(response.status, 503);
  assert.equal(response.headers.get('retry-after'), '7');
  assert.deepEqual(await response.json(), { detail: 'synthetic checkout unavailable' });
});

function authProxy() {
  const exports = {};
  const imports = {
    'next/server': { NextResponse },
    '@/lib/buyer-auth': {
      BUYER_ACCESS_PATH: '/auth', BUYER_SESSION_COOKIE: 'otdzen_buyer_session',
      isValidBuyerSession: async (token) => token === 'synthetic-buyer',
      sanitizeBuyerNextPath: (path) => path,
    },
    '@/lib/operator-auth': {
      OPERATOR_ACCESS_PATH: '/access', OPERATOR_SESSION_COOKIE: 'otdzen_operator_session',
      isValidOperatorSession: async (token) => token === 'synthetic-operator',
      sanitizeNextPath: (path) => path,
    },
  };
  vm.runInNewContext(compile('../src/proxy.ts'), {
    exports, URL, require: (name) => { assert.ok(name in imports, name); return imports[name]; },
  });
  return (path, method, cookie) => exports.proxy(new NextRequest(new URL(path, 'https://example.test'), {
    method, headers: cookie ? { cookie } : {},
  }));
}

test('auth middleware allows the exact anonymous intent POST, including query strings', async () => {
  const proxy = authProxy();
  for (const path of [intentPath, `${intentPath}?ignored=synthetic`]) {
    assert.equal((await proxy(path, 'POST')).headers.get('x-middleware-next'), '1');
  }
});

for (const method of ['GET', 'HEAD', 'OPTIONS', 'PUT', 'PATCH', 'DELETE']) {
  test(`anonymous ${method} intent requests still require a session`, async () => {
    const response = await authProxy()(intentPath, method);
    assert.equal(response.status, 401);
    assert.deepEqual(await response.json(), { detail: 'Unauthorized' });
  });
}

for (const path of [
  `${intentPath}/`, `${intentPath}/child`, `${intentPath}-extra`, `${intentPath}s`,
  '/api/public/other', '/api/public/Deal-check-intent',
  '/api/checkout-sessions', '/api/checkout-sessions/purchase/synthetic',
]) {
  test(`anonymous POST ${path} still requires a session`, async () => {
    assert.equal((await authProxy()(path, 'POST')).status, 401);
  });
}

test('non-public intent requests retain normal buyer and operator session handling', async () => {
  const proxy = authProxy();
  for (const cookie of ['otdzen_buyer_session=synthetic-buyer', 'otdzen_operator_session=synthetic-operator']) {
    assert.equal((await proxy(intentPath, 'GET', cookie)).headers.get('x-middleware-next'), '1');
    assert.equal((await proxy(`${intentPath}/child`, 'POST', cookie)).headers.get('x-middleware-next'), '1');
  }
});

test('anonymous account navigation retains the account-first auth redirect', async () => {
  const response = await authProxy()('/app/account', 'GET');
  assert.equal(response.status, 307);
  const target = new URL(response.headers.get('location'));
  assert.equal(target.pathname, '/auth');
  assert.equal(target.searchParams.get('next'), '/app/account');
});

function mount({ beaconAccepted = true, beaconThrows = false } = {}) {
  const calls = [];
  const storage = new Map();
  const location = new URL('https://example.test/?utm_source=Twitter&utm_campaign=ignore&email=ignore');
  const navigator = {
    sendBeacon(url, body) {
      calls.push({ kind: 'beacon', url, body });
      if (beaconThrows) throw new Error('beacon unavailable');
      return beaconAccepted;
    },
  };
  const context = {
    Blob, URL, URLSearchParams, Element, navigator, encodeURIComponent, console,
    window: {
      navigator, location,
      sessionStorage: {
        getItem: (k) => storage.get(k) ?? null,
        setItem: (k, v) => storage.set(k, v),
      },
    },
    fetch: async (url, options) => {
      calls.push({ kind: 'fetch', url, options });
      if (url === intentPath) throw new Error('blocked synthetic telemetry');
      assert.equal(url, '/api/checkout-sessions');
      return new Response('{}', { status: 401 });
    },
  };
  const imports = {
    react: { useState: (initial) => [initial, () => {}] },
    'react/jsx-runtime': jsxRuntime,
    'next/navigation': { useRouter: () => ({ push: (url) => calls.push({ kind: 'push', url }) }) },
    'lucide-react': {},
    '@otdzen/ui': { buttonClassName: () => '' },
  };
  function load(path) {
    const exports = {};
    vm.runInNewContext(compile(path), { ...context, exports,
      require: (name) => {
        assert.ok(name in imports, `Unexpected dependency: ${name}`);
        return imports[name];
      },
    });
    return exports;
  }
  const growth = load('../src/lib/growth-events.ts');
  imports['@/lib/growth-events'] = imports['../growth-events'] = growth;
  const intent = load('../src/lib/marketing/deal-check-intent.ts');
  imports['@/lib/marketing/deal-check-intent'] = intent;
  const { DealCheckIntent } = load('../src/components/marketing/DealCheckIntent.tsx');
  const { PackageCheckoutButton } = load('../src/components/PackageCheckoutButton.tsx');
  const button = PackageCheckoutButton({
    pricingPackage: { id: 'deal_check_pass', cta_label: 'Start deal check · $19', is_primary: true },
  }).props.children[0];
  const wrapper = DealCheckIntent({ sourceSection: 'home_hero', children: button });
  return { button, wrapper, calls, load, growth };
}

function authTarget(call) {
  assert.equal(call.kind, 'push');
  const url = new URL(call.url, 'https://example.test');
  assert.equal(url.pathname, '/auth');
  assert.equal(url.searchParams.get('mode'), 'create');
  assert.equal(url.searchParams.get('next'), '/app/account');
}

function clickThroughCapture(wrapper, button) {
  const enabledButton = { disabled: false };
  wrapper.props.onClickCapture({
    target: new Element(enabledButton), currentTarget: { contains: (el) => el === enabledButton },
  });
  return button.props.onClick();
}

test('logged-out Deal Check queues a closed beacon before checkout POST and the auth redirect', async () => {
  const { button, wrapper, calls } = mount();
  assert.equal(wrapper.props['data-deal-check-intent'], 'home_hero');
  await clickThroughCapture(wrapper, button);
  assert.deepEqual(calls.map(({ kind }) => kind), ['beacon', 'fetch', 'push']);
  assert.equal(calls[0].url, intentPath);
  assert.equal(calls[0].body.type, 'application/json');
  assert.deepEqual(JSON.parse(await calls[0].body.text()), {
    source_section: 'home_hero', acquisition_source: 'x', traffic_type: 'public',
  });
  assert.equal(calls[1].url, '/api/checkout-sessions');
  assert.equal(calls[1].options.method, 'POST');
  assert.equal(JSON.parse(calls[1].options.body).package_id, 'deal_check_pass');
  authTarget(calls[2]);
});

for (const options of [{ beaconAccepted: false }, { beaconThrows: true }]) {
  test(`beacon ${options.beaconThrows ? 'exception' : 'decline'} starts keepalive without blocking checkout`, async () => {
    const { button, wrapper, calls } = mount(options);
    await clickThroughCapture(wrapper, button);
    assert.deepEqual(calls.map(({ kind }) => kind), ['beacon', 'fetch', 'fetch', 'push']);
    assert.equal(calls[1].url, intentPath);
    assert.equal(calls[1].options.keepalive, true);
    assert.equal(calls[1].options.method, 'POST');
    assert.deepEqual(JSON.parse(calls[1].options.body), {
      source_section: 'home_hero', acquisition_source: 'x', traffic_type: 'public',
    });
    assert.equal(calls[2].url, '/api/checkout-sessions');
    authTarget(calls[3]);
  });
}

test('wrapper ignores non-button, disabled, and out-of-wrapper targets', () => {
  const { wrapper, calls } = mount();
  const currentTarget = { contains: (el) => !el.foreign };
  for (const target of [new Element(), new Element({ disabled: true }), new Element({ foreign: true })]) {
    wrapper.props.onClickCapture({ target, currentTarget });
  }
  assert.deepEqual(calls, []);
});

test('off-site audit links round-trip through the existing traffic classifier', () => {
  const { load, growth } = mount();
  const { AUDIT_LINKS, buildAuditLink } = load('../src/lib/marketing/audit-links.ts');
  const bySource = new Map();
  for (const link of Object.values(AUDIT_LINKS)) {
    const url = new URL(link, 'https://example.test');
    assert.equal(url.pathname, '/audit');
    const fields = growth.getFunnelTrafficProperties(url.searchParams);
    assert.equal(fields.traffic_type, 'public');
    bySource.set(fields.acquisition_source, url.searchParams.get('utm_medium'));
  }
  assert.deepEqual([...bySource.keys()].sort(), ['facebook', 'instagram', 'referral', 'x']);
  assert.equal(bySource.get('referral'), 'email');
  const custom = new URL(buildAuditLink('x', { medium: 'synthetic medium', campaign: 'A&B test' }), 'https://example.test');
  assert.equal(custom.searchParams.get('utm_medium'), 'synthetic medium');
  assert.equal(custom.searchParams.get('utm_campaign'), 'A&B test');
  assert.equal(growth.getFunnelTrafficProperties(custom.searchParams).acquisition_source, 'x');
});
