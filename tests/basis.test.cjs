const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const ts = require('typescript');
require.extensions['.ts'] = (module, filename) =>
  module._compile(
    ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
    }).outputText,
    filename,
  );

const { basisLabel, isBookmakerBacked } = require('../src/lib/campaignBuilder.ts');

test('a market pick is labelled as bookmaker implied, never tested', () => {
  assert.deepEqual(basisLabel({ basis: 'market', validated: false }), {
    label: 'Bookmaker implied',
    tone: 'neutral',
  });
});

test('a market+model pick is good only when it carries the gated blend', () => {
  assert.deepEqual(basisLabel({ basis: 'market+model', validated: true }), {
    label: 'Bookmaker + our model',
    tone: 'good',
  });
});

test('model-only and missing basis read as an early estimate', () => {
  for (const item of [{ basis: 'model_only' }, {}, { validated: true }, { basis: 'something-new' }]) {
    const out = basisLabel(item);
    assert.equal(out.tone, 'warn');
    assert.match(out.label, /^Early estimate: /);
  }
});

test('the Picks filter keeps market and market+model picks', () => {
  assert.equal(isBookmakerBacked({ basis: 'market' }), true);
  assert.equal(isBookmakerBacked({ basis: 'market+model' }), true);
  assert.equal(isBookmakerBacked({ basis: 'model_only' }), false);
  assert.equal(isBookmakerBacked({}), false);
});

const { chanceWord } = require('../src/lib/campaignBuilder.ts');

test('the percentage is never called a model probability for bookmaker-based picks', () => {
  assert.equal(chanceWord('market'), 'implied by the bookmaker price');
  assert.equal(chanceWord('market+model'), 'implied by the bookmaker price, adjusted by our model');
  assert.equal(chanceWord('model_only'), 'model probability');
  assert.equal(chanceWord(undefined), 'model probability');
});
