// Runs the shared conformance cases against web/core.js. `node --test tests/`
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const T = require('../web/core.js');
const load = p => JSON.parse(readFileSync(new URL('../' + p, import.meta.url)));
const O = load('ontology/base.json'), REG = load('specs/registry.json'), PRE = load('specs/presets.json');
const DATA = load('data/sample.json'), CASES = load('conformance/cases.json'), GOLDEN = load('conformance/rankings.golden.json');
const MODEL = load('models/ranker.json');

function parts(path) { return [...path.matchAll(/([^.[\]]+)|\[(\d+)\]/g)].map(m => m[2] !== undefined ? +m[2] : m[1]); }
function edit(doc, set = {}, del = []) {
  const d = structuredClone(doc);
  for (const [p, v] of Object.entries(set)) { const ps = parts(p), last = ps.pop(); let c = d; ps.forEach(k => c = c[k]); c[last] = structuredClone(v); }
  for (const p of del) { const ps = parts(p), last = ps.pop(); let c = d; ps.forEach(k => c = c[k]); if (Array.isArray(c)) c.splice(last, 1); else delete c[last]; }
  return d;
}
const paths = errs => [...new Set(errs.map(e => e.path))].sort();

for (const c of CASES.spec_cases) test(`spec: ${c.name}`, () => {
  const p = PRE[c.start];
  const o = c.extend ? T.applyExtension(O, p.extension) : O;
  assert.deepEqual(paths(T.validate(edit(p.spec, c.set, c.delete), o, REG)), [...c.expect].sort());
});
for (const c of CASES.extension_cases) test(`extension: ${c.name}`, () => {
  assert.deepEqual(paths(T.validateExtension(O, edit(PRE[c.start].extension, c.set, c.delete))), [...c.expect].sort());
});
CASES.ranking_cases.forEach((c, i) => test(`ranking ${i}: viewer ${c.viewer}, variant ${c.variant}`, () => {
  const specs = REG.concat(c.with_presets.map(j => PRE[j].spec));
  const v = DATA.viewers[c.viewer];
  const items = specs.flatMap(s => T.instantiate(s, O, DATA.rows, v, DATA.now));
  const got = T.rank(items, O, DATA.now, c.variant, T.initModel(MODEL.w)).map(x => [x.key, Math.round(x.score * 1e6) / 1e6]);
  assert.deepEqual(got, GOLDEN[i]);
}));
