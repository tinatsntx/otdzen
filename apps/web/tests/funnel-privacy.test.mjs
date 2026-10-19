import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

const exports = {};
vm.runInNewContext(ts.transpileModule(fs.readFileSync(new URL('../src/lib/growth-events.ts', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText, { exports });

test('source categories exclude arbitrary campaigns, click IDs, URLs and personal data', () => {
  for (const value of ['private@example.test', 'https://example.test/?token=private', 'google&email=private', '<script>', 'a'.repeat(1000)]) {
    const result = exports.getFunnelTrafficProperties(new URLSearchParams({ utm_source: value, utm_campaign: 'private', fbclid: 'private', traffic_type: 'private' }));
    assert.equal(JSON.stringify(result), JSON.stringify({ acquisition_source: 'other', traffic_type: 'public' }));
  }
  for (const source of ['direct', 'google', 'bing', 'facebook', 'instagram', 'x', 'referral']) {
    assert.equal(exports.getFunnelTrafficProperties(new URLSearchParams({ utm_source: source.toUpperCase() })).acquisition_source, source);
  }
  assert.equal(exports.getFunnelTrafficProperties(new URLSearchParams()).acquisition_source, 'unattributed');
  for (const traffic of ['internal', 'test']) {
    assert.equal(exports.getFunnelTrafficProperties(new URLSearchParams({ traffic_type: traffic })).traffic_type, traffic);
  }
});

test('only fixed X/Twitter source aliases normalize to the canonical x category', () => {
  for (const alias of ['x', 'X', 'twitter', 'Twitter', '  TWITTER  ']) {
    const properties = exports.getFunnelTrafficProperties(new URLSearchParams({ utm_source: alias, utm_campaign: 'private', fbclid: 'private' }));
    assert.equal(properties.acquisition_source, 'x');
    assert.equal(JSON.stringify(properties), JSON.stringify({ acquisition_source: 'x', traffic_type: 'public' }));
  }
  for (const unapproved of ['twitter.com', 'x.com', 'https://x.com/private?token=private', 'twitter-private@example.test', 'x?email=private@example.test']) {
    assert.equal(exports.getFunnelTrafficProperties(new URLSearchParams({ utm_source: unapproved })).acquisition_source, 'other');
  }
});
