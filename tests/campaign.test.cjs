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

const { campaignNeedsResultRefresh, dayIsWon, firstUnseenWonFrom, shouldFetchSportyBetCode, wonDayKey } = require('../src/lib/campaign.ts');

function campaignWithDays(id, days) {
  return {
    id,
    name: id,
    status: 'live',
    days: days.length,
    oddsMin: 1.7,
    oddsMax: 2.4,
    targetOdds: 2,
    legs: [],
    track: days.map((day) => ({
      dayIndex: day.dayIndex,
      date: '',
      status: day.status,
      combinedOdds: 2,
      legs: [],
    })),
  };
}

test('won and complete count as a successful day, void does not', () => {
  assert.equal(dayIsWon('won'), true);
  assert.equal(dayIsWon('complete'), true);
  assert.equal(dayIsWon('void'), false);
  assert.equal(dayIsWon('lost'), false);
  assert.equal(dayIsWon('live'), false);
});

test('first unseen won day skips already celebrated keys and non-wins', () => {
  const campaign = campaignWithDays('c1', [
    { dayIndex: 1, status: 'won' },
    { dayIndex: 2, status: 'live' },
    { dayIndex: 3, status: 'won' },
  ]);
  const first = firstUnseenWonFrom([campaign], [wonDayKey('c1', 1)]);
  assert.ok(first);
  assert.equal(first.day.dayIndex, 3);
  assert.equal(firstUnseenWonFrom([campaign], [wonDayKey('c1', 1), wonDayKey('c1', 3)]), null);
});

test('lost and void days are never queued for the win motion', () => {
  const campaign = campaignWithDays('c2', [
    { dayIndex: 1, status: 'lost' },
    { dayIndex: 2, status: 'void' },
    { dayIndex: 3, status: 'upcoming' },
  ]);
  assert.equal(firstUnseenWonFrom([campaign], []), null);
});

test('live days with pending legs keep polling for results', () => {
  const pending = campaignWithDays('c3', [{ dayIndex: 1, status: 'live' }]);
  pending.track[0].legs = [{ status: 'pending' }];
  const won = campaignWithDays('c4', [{ dayIndex: 1, status: 'won' }]);
  won.track[0].legs = [{ status: 'won' }];
  assert.equal(campaignNeedsResultRefresh(pending), true);
  assert.equal(campaignNeedsResultRefresh(won), false);
});

test('pending SportyBet codes keep polling after the slip is published', () => {
  const waiting = campaignWithDays('c5', [{ dayIndex: 1, status: 'live' }]);
  waiting.track[0].legs = [{ status: 'won' }];
  waiting.track[0].sportybet = { book: 'SportyBet', country: 'ng', status: 'pending', note: 'Preparing' };
  assert.equal(campaignNeedsResultRefresh(waiting), true);
  waiting.track[0].sportybet.status = 'ready';
  waiting.track[0].sportybet.code = 'ABC12D';
  assert.equal(campaignNeedsResultRefresh(waiting), false);
});

test('SportyBet code is fetched on load unless a code is already stored', () => {
  assert.equal(shouldFetchSportyBetCode(null), true);
  assert.equal(shouldFetchSportyBetCode({ status: 'pending' }), true);
  assert.equal(shouldFetchSportyBetCode({ status: 'unavailable' }), true);
  assert.equal(shouldFetchSportyBetCode({ status: 'ready' }), true);
  assert.equal(shouldFetchSportyBetCode({ status: 'ready', code: 'ABC12D' }), false);
});
