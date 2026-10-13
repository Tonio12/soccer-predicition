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
const { createRefresher } = require('../src/lib/refresher.ts');

function hooks() {
  const log = [];
  return {
    log,
    hooks: {
      onStart: () => log.push('start'),
      onEnd: () => log.push('end'),
      onError: (e) => log.push('error:' + e.message),
    },
  };
}

test('a refresh runs once and clears the flag', async () => {
  const { log, hooks: h } = hooks();
  let calls = 0;
  const run = createRefresher(async () => { calls += 1; }, h);
  await run();
  assert.equal(calls, 1);
  assert.deepEqual(log, ['start', 'end']);
});

test('a second pull while one is in flight is ignored', async () => {
  const { log, hooks: h } = hooks();
  let release;
  let calls = 0;
  const run = createRefresher(() => new Promise((resolve) => { calls += 1; release = resolve; }), h);
  const first = run();
  await run();
  await run();
  assert.equal(calls, 1);
  release();
  await first;
  assert.deepEqual(log, ['start', 'end']);
});

test('failures are reported and the flag still clears so another pull can run', async () => {
  const { log, hooks: h } = hooks();
  let fail = true;
  const run = createRefresher(async () => { if (fail) throw new Error('offline'); }, h);
  await run();
  assert.deepEqual(log, ['start', 'error:offline', 'end']);
  fail = false;
  await run();
  assert.deepEqual(log.slice(3), ['start', 'end']);
});
