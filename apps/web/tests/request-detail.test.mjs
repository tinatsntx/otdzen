import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';
import * as React from 'react';
import * as jsxRuntime from 'react/jsx-runtime';
import { renderToStaticMarkup } from 'react-dom/server';

async function renderRequest(targetOtd) {
  const source = fs.readFileSync(new URL('../src/app/app/requests/[id]/page.tsx', import.meta.url), 'utf8');
  const exports = {};
  const request = {
    id: 1, buyer_id: 1, make: 'Toyota', model: 'Camry', trim: 'LE', year_range: '2026',
    target_otd: targetOtd, msrp_cap: null, finance_mode: 'cash', radius_miles: 100,
    color_preferences: [], option_constraints: [], status: 'needs_dealer_coverage',
    best_otd: null, best_clean_otd: null, dealers_contacted: 0,
  };
  const emptyComponent = () => null;
  const imports = {
    react: React,
    'react/jsx-runtime': jsxRuntime,
    'next/link': { default: ({ children }) => React.createElement('a', null, children) },
    'next/navigation': { notFound: () => { throw new Error('Unexpected 404'); } },
    '@/lib/server-api': {
      fetchApiJsonStrict: async () => request,
      fetchApiJson: async () => null,
    },
    '@/lib/request-status': {
      formatRequestSearchArea: () => 'Austin, Texas',
      formatRequestStatusLabel: (status) => status,
      formatVehicleRequestLabel: (request) => [request.year_range ?? 'New', request.make, request.model, request.trim].filter(Boolean).join(' '),
    },
    '@/lib/internal-records': { isInternalDealerRecord: () => false },
    '@/lib/audit-events': {},
  };
  vm.runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
  }).outputText, {
    exports, require: (name) => {
      if (name === 'lucide-react') return new Proxy({}, { get: () => emptyComponent });
      if (name.startsWith('@/components/')) return { default: emptyComponent };
      assert.ok(name in imports, 'Unexpected dependency: ' + name);
      return imports[name];
    },
  });
  return renderToStaticMarkup(await exports.default({ params: Promise.resolve({ id: '1' }) }));
}

test('an imported request with no target price renders its workspace', async () => {
  const html = await renderRequest(null);
  assert.match(html, /2026 Toyota Camry LE/);
  assert.match(html, /Target OTD: <span[^>]*>--<\/span>/);
  assert.doesNotMatch(html, /\$0(?:<|\.)/);
});

test('a request with a target price retains its formatted amount', async () => {
  const html = await renderRequest(34539);
  assert.match(html, /Target OTD: <span[^>]*>\$34,539<\/span>/);
});
