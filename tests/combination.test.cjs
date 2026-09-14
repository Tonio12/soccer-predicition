const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const ts = require('typescript');
require.extensions['.ts'] = (module, filename) => module._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText, filename);
const { buildHomeDemo } = require('../src/data/homeDemo.ts');
const { resolveCombination } = require('../src/lib/combination.ts');

test('demo combines distinct matches at the product of quoted odds', () => {
  const { bundles, combination } = buildHomeDemo();
  const result = resolveCombination(combination, bundles);
  assert.equal(result.legs.length, 3);
  assert.equal(result.combinedOdds, 2);
  assert.equal(new Set(result.legs.map(({ leg }) => leg.matchId)).size, 3);
  for (const { leg, bundle } of result.legs) assert.ok(bundle.markets.some(m => m.label === leg.label && m.isDemo));
});
test('recalculates the total rather than trusting a stale total', () => {
  const { bundles, combination } = buildHomeDemo();
  combination.combinedOdds = 999;
  assert.equal(resolveCombination(combination, bundles).combinedOdds, 2);
});
for (const [label, mutate] of [
  ['missing fixture', (c, b) => b.splice(b.findIndex(x => x.match.id === c.legs[0].matchId), 1)],
  ['withheld selection', (c, b) => b.find(x => x.match.id === c.legs[0].matchId).withheldReason = 'Flagged'],
  ['postponed fixture', (c, b) => b.find(x => x.match.id === c.legs[0].matchId).match.status = 'postponed'],
  ['duplicate fixture', c => c.legs.push(c.legs[0])],
  ['invalid odds', c => c.legs[0].odds = NaN],
  ['odds below one', c => c.legs[0].odds = 0.8],
  ['mixed price providers', c => c.legs[0].book = 'another provider'],
]) test(`withholds the entire combination for ${label}`, () => {
  const { bundles, combination } = buildHomeDemo();
  mutate(combination, bundles);
  assert.equal(resolveCombination(combination, bundles), null);
});
test('empty combinations remain unavailable', () => {
  assert.equal(resolveCombination(null, []), null);
  assert.equal(resolveCombination({ legs: [] }, []), null);
});
