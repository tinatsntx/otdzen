import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';
import * as jsxRuntime from 'react/jsx-runtime';
const compile = (path) => ts.transpileModule(fs.readFileSync(new URL(path, import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
}).outputText;
const growthExports = {};
vm.runInNewContext(compile('../src/lib/growth-events.ts'), { exports: growthExports });
function mount({ query = '', respond = () => new Promise(() => {}) } = {}) {
  const slots = [];
  let cursor, tree;
  const effects = [];
  const hooks = {
    useState(initial) {
      const i = cursor++;
      if (!(i in slots)) slots[i] = { value: initial };
      return [slots[i].value, (value) => { slots[i].value = typeof value === 'function' ? value(slots[i].value) : value; }];
    },
    useRef(initial) { const i = cursor++; return slots[i] ??= { current: initial }; },
    useMemo(fn) { cursor++; return fn(); },
    useEffect(fn) { const i = cursor++; if (!(i in slots)) { slots[i] = {}; effects.push(fn); } },
  };
  const imports = {
    react: hooks, 'react/jsx-runtime': jsxRuntime, 'next/link': {}, 'lucide-react': {},
    'next/navigation': { useRouter: () => ({ replace() {} }) },
    '@/lib/api': { getPublicApiUrl: (path) => path },
    '@/lib/funnel-context': { appendFunnelContext() {}, trackFunnelStage() {} },
    '@/lib/public-audit-request': { requestPublicAuditJson: respond },
    '@/content/marketingCopy': { quoteAuditCopy: { loadingSteps: ['Reading'], parseFailure: 'Could not read quote', networkFailure: 'Try again' } },
    '@/lib/growth-events': growthExports,
  };
  const sampleExports = {};
  vm.runInNewContext(compile('../src/lib/marketing/sampleTeardown.ts'), { exports: sampleExports });
  imports['@/lib/marketing/sampleTeardown'] = sampleExports;
  const exports = {};
  vm.runInNewContext(compile('../src/components/PublicQuoteAuditWorkbench.tsx'), {
    exports, require: (name) => { assert.ok(name in imports, name); return imports[name]; },
    URLSearchParams, AbortController, FormData, console,
    window: { innerWidth: 390, setTimeout() {}, setInterval() {}, clearInterval() {}, clearTimeout() {} },
  });
  const nodes = () => {
    const all = [];
    function visit(node) { if (!node || typeof node !== 'object') return; all.push(node); [node.props?.children].flat(Infinity).forEach(visit); }
    visit(tree); return all;
  };
  const view = {
    render() { cursor = 0; tree = exports.default({ searchParamKey: query }); },
    find: (predicate) => nodes().find(predicate),
    async flush() { await new Promise((resolve) => setImmediate(resolve)); view.render(); },
    startEffects() { return effects.map((fn) => fn()); },
    replayEffects() { return effects.map((fn) => fn()); },
    async submit() { return view.find((n) => n.type === 'form').props.onSubmit({ preventDefault() {} }); },
    click(label) { view.find((n) => n.type === 'button' && [n.props.children].flat().includes(label)).props.onClick(); view.render(); },
    text(value) { view.find((n) => n.type === 'textarea').props.onChange({ target: { value } }); view.render(); },
  };
  view.render(); return view;
}
const pending = () => { let resolve; const promise = new Promise((r) => { resolve = r; }); return { promise, resolve }; };
test('audit submits only source and traffic categories from campaign query state', async () => {
  for (const [source, expected] of [['GOOGLE', 'google'], ['Twitter', 'x'], ['x', 'x'], ['private@example.test', 'other']]) {
    let body;
    const view = mount({ query: new URLSearchParams({ utm_source: source, utm_campaign: 'private', fbclid: 'private', traffic_type: 'test' }).toString(),
      respond: async (_, options) => { body = options.body; throw new Error('synthetic network failure'); } });
    view.text('Synthetic sale price $30000, fees $225, OTD $30225');
    await view.submit();
    assert.equal(body.get('acquisition_source_category'), expected);
    assert.equal(body.get('traffic_type_category'), 'test');
    assert.equal(body.has('utm_source'), false);
    assert.equal(body.has('utm_campaign'), false);
    assert.equal(body.has('fbclid'), false);
  }
});
test('switching to a sample cancels a pending submit and ignores its late result', async () => {
  const reply = pending();
  let signal;
  const view = mount({ respond: (_, __, value) => { signal = value; return reply.promise; } });
  view.text('Synthetic sale price $30000, doc fee $225, tax $2000, OTD $32225');
  const submission = view.submit(); view.render();
  view.click('Run sample teardown');
  assert.equal(signal.aborted, true);
  const sample = view.find((n) => n.type?.name === 'AuditResult').props.audit;
  reply.resolve({ response: { ok: true }, payload: { ...sample, summary: 'Late stale response' } });
  await submission; await view.flush();
  assert.equal(view.find((n) => n.type?.name === 'AuditResult').props.isSampleResult, true);
  assert.equal(view.find((n) => n.type?.name === 'AuditResult').props.audit.summary, sample.summary);
});
test('failed submit retains pasted input and enables a retry', async () => {
  const view = mount({ respond: async () => { throw new Error('response took too long'); } });
  const text = 'Synthetic sale price $30000, fees $225, OTD $30225';
  view.text(text); await view.submit(); await view.flush();
  assert.equal(view.find((n) => n.type === 'textarea').props.value, text);
  assert.equal(view.find((n) => n.type === 'button' && n.props.type === 'submit').props.disabled, false);
  assert.ok(view.find((n) => n.props?.id === 'audit-error'));
});
test('saved audit effect survives cleanup/replay before the first response', async () => {
  const attempts = [];
  const view = mount({ query: 'session=synthetic', respond: (_, __, signal) => { const request = pending(); attempts.push({ ...request, signal }); return request.promise; } });
  view.startEffects().forEach((cleanup) => cleanup?.());
  view.replayEffects();
  assert.equal(attempts.length, 2);
  assert.equal(attempts[0].signal.aborted, true);
  view.click('Run sample teardown');
  const sample = view.find((n) => n.type?.name === 'AuditResult').props.audit;
  attempts.forEach(({ resolve }) => resolve({ response: { ok: true }, payload: sample }));
  await view.flush();
  assert.equal(view.find((n) => n.type?.name === 'AuditResult').props.isSampleResult, true);
});
test('network submit errors show the recovery copy, not raw browser text', async () => {
  const view = mount({ respond: async () => { throw new Error('Failed to fetch'); } });
  view.text('Synthetic sale price $30000, fees $225, tax $2000, OTD $32225');
  await view.submit(); await view.flush();
  assert.ok(view.find((n) => n.props?.id === 'audit-error'));
  assert.ok(view.find((n) => [n.props?.children].flat(Infinity).includes('Try again')), 'recovery copy shown');
  assert.equal(view.find((n) => [n.props?.children].flat(Infinity).includes('Failed to fetch')), undefined, 'raw browser text not shown');
});
test('saved audit network errors show the recovery copy, not raw browser text', async () => {
  const view = mount({ query: 'session=synthetic', respond: async () => { throw new Error('Failed to fetch'); } });
  view.startEffects(); await view.flush();
  assert.ok(view.find((n) => n.props?.id === 'audit-error'));
  assert.ok(view.find((n) => [n.props?.children].flat(Infinity).includes('Try again')), 'recovery copy shown');
  assert.equal(view.find((n) => [n.props?.children].flat(Infinity).includes('Failed to fetch')), undefined, 'raw browser text not shown');
});
test('retry saved audit refetches after a loaded audit is cleared by a failed submit', async () => {
  const sampleView = mount({});
  sampleView.click('Run sample teardown');
  const sample = sampleView.find((n) => n.type?.name === 'AuditResult').props.audit;
  let savedCalls = 0;
  const view = mount({
    query: 'session=synthetic',
    respond: async (url) => {
      if (url.includes('synthetic')) { savedCalls += 1; return { response: { ok: true }, payload: sample }; }
      throw new Error('Failed to fetch');
    },
  });
  view.startEffects(); await view.flush();
  assert.equal(savedCalls, 1);
  assert.ok(view.find((n) => n.type?.name === 'AuditResult'));
  view.text('Synthetic sale price $30000, fees $225, tax $2000, OTD $32225');
  await view.submit(); await view.flush();
  assert.ok(view.find((n) => n.props?.id === 'audit-error'));
  view.click('Retry saved audit');
  view.replayEffects(); await view.flush();
  assert.equal(savedCalls, 2, 'retry must refetch the saved audit');
  assert.ok(view.find((n) => n.type?.name === 'AuditResult'));
});
test('saved audit HTTP error shows the server detail, not the network recovery copy', async () => {
  const view = mount({ query: 'session=synthetic', respond: async () => ({ response: { ok: false }, payload: { detail: 'Audit session not found' } }) });
  view.startEffects(); await view.flush();
  assert.ok(view.find((n) => [n.props?.children].flat(Infinity).includes('Audit session not found')), 'server detail shown');
});
test('malformed saved audit payload shows the parse copy, not the network copy', async () => {
  const view = mount({ query: 'session=synthetic', respond: async () => ({ response: { ok: true }, payload: {} }) });
  view.startEffects(); await view.flush();
  assert.ok(view.find((n) => [n.props?.children].flat(Infinity).includes('Could not read quote')), 'parse copy shown');
  assert.equal(view.find((n) => [n.props?.children].flat(Infinity).includes('Try again')), undefined, 'network copy not shown');
});
test('opening the upload or camera picker does not cancel an in-flight saved audit load', async () => {
  for (const label of ['Upload file or photo', 'Take photo']) {
    let signal;
    const gate = pending();
    const view = mount({ query: 'session=synthetic', respond: (_, __, value) => { signal = value; return gate.promise; } });
    view.startEffects();
    view.find((n) => n.props?.label === label).props.onClick(); view.render();
    assert.equal(signal.aborted, false, `${label} must not abort the saved load on picker open`);
  }
});
test('cancelling the native picker leaves the saved audit load able to complete', async () => {
  const sampleView = mount({});
  sampleView.click('Run sample teardown');
  const sample = sampleView.find((n) => n.type?.name === 'AuditResult').props.audit;
  let signal; const gate = pending();
  const view = mount({ query: 'session=synthetic', respond: (_, __, value) => { signal = value; return gate.promise; } });
  view.startEffects();
  view.find((n) => n.props?.label === 'Upload file or photo').props.onClick(); view.render();
  // Native picker cancelled: no file change event fires at all.
  gate.resolve({ response: { ok: true }, payload: sample });
  await view.flush();
  assert.equal(signal.aborted, false);
  assert.ok(view.find((n) => n.type?.name === 'AuditResult'), 'saved audit result renders after picker cancel');
});
test('selecting a file after opening the picker cancels the saved load and keeps the file', async () => {
  const sampleView = mount({});
  sampleView.click('Run sample teardown');
  const sample = sampleView.find((n) => n.type?.name === 'AuditResult').props.audit;
  let signal; const gate = pending();
  const view = mount({ query: 'session=synthetic', respond: (_, __, value) => { signal = value; return gate.promise; } });
  view.startEffects();
  view.find((n) => n.props?.label === 'Upload file or photo').props.onClick(); view.render();
  assert.equal(signal.aborted, false, 'picker open must not abort');
  view.find((n) => n.props?.id === 'public-audit-file-upload').props.onChange({ target: { files: [{ name: 'synthetic.txt', type: 'text/plain', size: 100 }], value: '' } });
  view.render();
  assert.equal(signal.aborted, true, 'actual file selection cancels the saved load');
  gate.resolve({ response: { ok: true }, payload: sample });
  await view.flush();
  assert.equal(view.find((n) => n.type?.name === 'AuditResult'), undefined, 'late saved response is ignored after file selection');
  assert.ok(view.find((n) => n.type === 'button' && n.props.type === 'submit' && [n.props.children].flat(Infinity).includes('Audit selected quote')), 'selected file is kept and offered for audit');
});
test('an empty file change (picker dismissed with no selection) does not cancel the saved load', async () => {
  let signal;
  const gate = pending();
  const view = mount({ query: 'session=synthetic', respond: (_, __, value) => { signal = value; return gate.promise; } });
  view.startEffects();
  view.find((n) => n.props?.id === 'public-audit-file-upload').props.onChange({ target: { files: [], value: '' } });
  view.render();
  assert.equal(signal.aborted, false);
});
test('dismissing the picker after a failed saved load keeps the error and Retry saved audit', async () => {
  const view = mount({ query: 'session=synthetic', respond: async () => { throw new Error('Failed to fetch'); } });
  view.startEffects(); await view.flush();
  assert.ok(view.find((n) => n.props?.id === 'audit-error'));
  for (const label of ['Upload file or photo', 'Take photo']) {
    view.find((n) => n.props?.label === label).props.onClick(); view.render();
    assert.ok(view.find((n) => n.props?.id === 'audit-error'), `error remains after opening ${label}`);
    assert.ok(view.find((n) => [n.props?.children].flat(Infinity).includes('Retry saved audit')), `Retry remains after opening ${label}`);
  }
});
