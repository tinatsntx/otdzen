import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';
import * as jsxRuntime from 'react/jsx-runtime';
import { renderToStaticMarkup } from 'react-dom/server';

const compile = (path) => ts.transpileModule(fs.readFileSync(new URL(path, import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
}).outputText;

// Exercise the component's state/effect lifecycle, including remounts, using
// the actual storage helpers. Fetch is entirely synthetic in this Node suite.
function mount({ query = 'checkout=success&session_id=cs_synthetic', storage = new Map(), blocked = false,
  respond = async () => new Response(JSON.stringify(paid)), } = {}) {
  const slots = [];
  let cursor = 0;
  let dirty = true;
  let tree;
  let effects = [];
  const calls = [];
  const same = (a, b) => a?.length === b?.length && a.every((value, index) => Object.is(value, b[index]));
  const hooks = {
    useState(initial) {
      const index = cursor++;
      if (!(index in slots)) slots[index] = { value: initial };
      return [slots[index].value, (value) => { slots[index].value = value; dirty = true; }];
    },
    useRef(initial) {
      const index = cursor++;
      if (!(index in slots)) slots[index] = { current: initial };
      return slots[index];
    },
    useCallback(fn, deps) {
      const index = cursor++;
      if (!same(slots[index]?.deps, deps)) slots[index] = { value: fn, deps };
      return slots[index].value;
    },
    useEffect(fn, deps) {
      const index = cursor++;
      if (!same(slots[index]?.deps, deps)) {
        effects.push(() => { slots[index]?.cleanup?.(); slots[index] = { deps, cleanup: fn() }; });
      }
    },
  };
  const sessionStorage = Object.fromEntries(['getItem', 'setItem', 'removeItem'].map((method) => [method, (key, value) => {
    if (blocked) throw new Error('Storage unavailable');
    if (method === 'getItem') return storage.get(key) ?? null;
    if (method === 'setItem') storage.set(key, value);
    if (method === 'removeItem') storage.delete(key);
  }]));
  const imports = {
    react: hooks, 'react/jsx-runtime': jsxRuntime,
    'next/navigation': { useSearchParams: () => new URLSearchParams(query), useRouter: () => ({}) },
    'lucide-react': {}, '@otdzen/ui': {},
  };
  const context = {
    require: (name) => { assert.ok(name in imports, `Unexpected dependency: ${name}`); return imports[name]; },
    window: { sessionStorage },
    fetch: async (url, options) => { calls.push({ url, options }); return respond(url); },
    encodeURIComponent, console,
  };
  const storageExports = {};
  vm.runInNewContext(compile('../src/components/PackageCheckoutButton.tsx'), { ...context, exports: storageExports });
  imports['@/components/PackageCheckoutButton'] = storageExports;
  const exports = {};
  vm.runInNewContext(compile('../src/components/PurchaseCheckoutStatus.tsx'), { ...context, exports });

  function render() {
    cursor = 0;
    dirty = false;
    const element = exports.PurchaseCheckoutStatus();
    tree = typeof element?.type === 'function' ? element.type(element.props) : element;
    const pendingEffects = effects;
    effects = [];
    pendingEffects.forEach((run) => run());
  }
  return {
    calls, storage,
    async settle() {
      for (let i = 0; i < 20; i++) {
        if (dirty) render();
        await new Promise((resolve) => setImmediate(resolve));
        if (!dirty) return;
      }
      assert.fail('Component did not settle');
    },
    html: () => renderToStaticMarkup(tree),
    async check() {
      const children = tree.props.children.flat(Infinity);
      children.find((child) => child?.type === 'button').props.onClick();
      await this.settle();
    },
    unmount() { slots.forEach((slot) => slot.cleanup?.()); },
  };
}

const paid = { id: 19, package_id: 'deal_check_pass', status: 'paid', entitlement_status: 'active' };
const response = (payload, status = 200) => new Response(JSON.stringify(payload), { status });

for (const packageId of ['deal_check_pass', 'closing_shield_only']) {
  for (const blocked of [false, true]) {
    test(`${packageId}: fresh tab and refresh work with ${blocked ? 'blocked' : 'empty'} storage`, async () => {
      const options = { blocked, respond: async () => response({ ...paid, package_id: packageId }) };
      const first = mount(options);
      await first.settle();
      assert.match(first.html(), /Payment confirmed/);
      assert.match(first.html(), /href="\/app"/);
      first.unmount();
      const refreshed = mount(options);
      await refreshed.settle();
      assert.match(refreshed.html(), /Payment confirmed/);
      assert.equal(refreshed.calls[0].url, '/api/checkout-sessions/purchase?session_id=cs_synthetic');
      assert.equal(refreshed.calls[0].options.cache, 'no-store');
      assert.equal(refreshed.calls.length, 1);
    });
  }
}

test('return remains recoverable after paid status removes its saved attempt', async () => {
  const storage = new Map([
    ['otdzen.package-checkout.attempt.deal_check_pass', JSON.stringify({ idempotencyKey: 'synthetic-retry', purchaseId: 19 })],
    ['otdzen.package-checkout.latest-package', 'deal_check_pass'],
  ]);
  const first = mount({ storage });
  await first.settle();
  assert.match(first.html(), /Payment confirmed/);
  assert.equal(storage.size, 0);
  first.unmount();
  const refreshed = mount({ storage });
  await refreshed.settle();
  assert.match(refreshed.html(), /Payment confirmed/);
});

test('pending confirmation can be checked again and a later refund removes access guidance', async () => {
  let payload = { ...paid, status: 'checkout_created', entitlement_status: 'pending' };
  const view = mount({ respond: async () => response(payload) });
  await view.settle();
  assert.match(view.html(), /still being confirmed/);
  assert.doesNotMatch(view.html(), /Continue to your workspace/);
  payload = paid;
  await view.check();
  assert.match(view.html(), /Payment confirmed/);
  payload = { ...paid, status: 'refunded', entitlement_status: 'revoked' };
  await view.check();
  assert.match(view.html(), /was refunded/);
  assert.doesNotMatch(view.html(), /Payment confirmed|Continue to your workspace/);
});

test('legacy return can recheck its own purchase after terminal storage cleanup', async () => {
  const storage = new Map([
    ['otdzen.package-checkout.attempt.deal_check_pass', JSON.stringify({ idempotencyKey: 'synthetic-retry', purchaseId: 19 })],
    ['otdzen.package-checkout.latest-package', 'deal_check_pass'],
  ]);
  const view = mount({ query: 'checkout=success&package=deal_check_pass', storage });
  await view.settle();
  assert.equal(storage.size, 0);
  await view.check();
  assert.match(view.html(), /Payment confirmed/);
  assert.deepEqual(view.calls.map((call) => call.url), ['/api/purchases/19', '/api/purchases/19']);
});

test('an explicitly empty session never falls back to the latest stored purchase', async () => {
  const view = mount({ query: 'checkout=success&session_id=', respond: async () => response({}, 422) });
  await view.settle();
  assert.equal(view.calls[0].url, '/api/checkout-sessions/purchase?session_id=');
  assert.match(view.html(), /could not find this checkout/);
});

test('network failure on recheck removes stale paid guidance without claiming a charge outcome', async () => {
  let fail = false;
  const view = mount({ respond: async () => { if (fail) throw new Error('offline'); return response(paid); } });
  await view.settle();
  fail = true;
  await view.check();
  assert.match(view.html(), /may still be processing/);
  assert.doesNotMatch(view.html(), /Payment confirmed|Continue to your workspace|has not been charged/);
});

for (const status of [401, 403, 404, 422, 503]) {
  test(`lookup failure ${status} cannot display an unrelated local purchase`, async () => {
    const storage = new Map([
      ['otdzen.package-checkout.attempt.deal_check_pass', JSON.stringify({ idempotencyKey: 'synthetic-other', purchaseId: 44 })],
      ['otdzen.package-checkout.latest-package', 'deal_check_pass'],
    ]);
    const view = mount({ storage, respond: async () => response({ detail: 'Private provider text must not be rendered' }, status) });
    await view.settle();
    assert.equal(view.calls.length, 1);
    assert.match(view.html(), /role="alert"/);
    assert.doesNotMatch(view.html(), /Payment confirmed|Private provider text|Continue to your workspace/);
    assert.equal(storage.size, 2);
  });
}

for (const status of ['failed', 'expired']) {
  test(`${status} return never offers paid access`, async () => {
    const view = mount({ respond: async () => response({ ...paid, status, entitlement_status: 'pending' }) });
    await view.settle();
    assert.match(view.html(), /did not complete/);
    assert.doesNotMatch(view.html(), /Payment confirmed|Continue to your workspace/);
  });
}

test('unmounted return cannot clear a newer checkout attempt when its old response arrives', async () => {
  let finish;
  const storage = new Map([
    ['otdzen.package-checkout.attempt.deal_check_pass', JSON.stringify({ idempotencyKey: 'synthetic-retry', purchaseId: 19 })],
    ['otdzen.package-checkout.latest-package', 'deal_check_pass'],
  ]);
  const view = mount({ storage, respond: () => new Promise((resolve) => { finish = resolve; }) });
  await view.settle();
  view.unmount();
  finish(response(paid));
  await view.settle();
  assert.equal(storage.size, 2);
});

test('checkout lookup proxy is GET-only, passes auth and query, and never caches status', async () => {
  const exports = {};
  const calls = [];
  vm.runInNewContext(compile('../src/app/api/[...path]/route.ts'), {
    exports, Headers, Response, URL,
    require: (name) => {
      assert.equal(name, '@/lib/api-proxy');
      return { getUpstreamBaseUrl: () => 'http://127.0.0.1:8000', buildUpstreamHeaders: async () => new Headers({ authorization: 'Bearer synthetic' }) };
    },
    fetch: async (url, options) => { calls.push({ url, options }); return response(paid); },
  });
  const context = { params: Promise.resolve({ path: ['checkout-sessions', 'purchase'] }) };
  const get = await exports.GET({ method: 'GET', nextUrl: { search: '?session_id=cs_synthetic' } }, context);
  assert.equal(get.headers.get('cache-control'), 'private, no-store');
  assert.equal(calls[0].url.search, '?session_id=cs_synthetic');
  assert.equal(calls[0].options.headers.get('authorization'), 'Bearer synthetic');
  assert.equal(calls[0].options.cache, 'no-store');
  const post = await exports.POST({ method: 'POST' }, context);
  assert.equal(post.status, 404);
  assert.equal(calls.length, 1);
});
