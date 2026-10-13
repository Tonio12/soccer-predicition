const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const ts = require('typescript');
const Module = require('node:module');
const realLoad = Module._load;
Module._load = function (request, ...rest) {
  if (request === '@react-native-async-storage/async-storage') return { default: {} };
  return realLoad.call(this, request, ...rest);
};
require.extensions['.ts'] = (module, filename) =>
  module._compile(
    ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
    }).outputText,
    filename,
  );
const { createCatalogStore, formatAgo, catalogKey } = require('../src/lib/catalogStore.ts');

function memory(initial = {}) {
  const data = { ...initial };
  return {
    data,
    getItem: async (k) => (k in data ? data[k] : null),
    setItem: async (k, v) => { data[k] = v; },
  };
}

test('a saved catalog comes back with its save time, per time zone', async () => {
  const storage = memory();
  const store = createCatalogStore(storage, () => new Date('2026-10-13T10:00:00Z'));
  await store.save('Europe/London', { bundles: [{ id: 1 }] });
  const back = await store.read('Europe/London');
  assert.deepEqual(back.payload, { bundles: [{ id: 1 }] });
  assert.equal(back.savedAt, '2026-10-13T10:00:00.000Z');
  assert.equal(await store.read('UTC'), null);
  assert.notEqual(catalogKey('UTC'), catalogKey('Europe/London'));
});

test('corrupt or blocked storage never throws', async () => {
  const bad = memory({ [catalogKey('UTC')]: '{not json' });
  assert.equal(await createCatalogStore(bad).read('UTC'), null);
  const broken = { getItem: async () => { throw new Error('blocked'); }, setItem: async () => { throw new Error('full'); } };
  const store = createCatalogStore(broken);
  assert.equal(await store.read('UTC'), null);
  await store.save('UTC', {});
});

test('age labels', () => {
  const now = new Date('2026-10-13T12:00:00Z').getTime();
  assert.equal(formatAgo('2026-10-13T11:59:40Z', now), 'just now');
  assert.equal(formatAgo('2026-10-13T11:30:00Z', now), '30 min ago');
  assert.equal(formatAgo('2026-10-13T08:00:00Z', now), '4 h ago');
  assert.equal(formatAgo('2026-10-09T12:00:00Z', now), '4 days ago');
  assert.equal(formatAgo(null, now), null);
});
