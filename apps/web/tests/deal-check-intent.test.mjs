import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';
import * as jsxRuntime from 'react/jsx-runtime';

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
