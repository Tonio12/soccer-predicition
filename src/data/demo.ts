import type { Campaign, FormItem, MatchBundle, StatRow } from '@/src/types/football';

function iso(hoursFromNow: number): string {
  return new Date(Date.now() + hoursFromNow * 3600000).toISOString();
}

function form(prefix: string, results: Array<FormItem['result']>): FormItem[] {
  return results.map((result, index) => ({
    id: `${prefix}-${index}`,
    opponent: ['Fulham', 'Brentford', 'Everton', 'West Ham', 'Leeds'][index] ?? 'Opponent',
    dateUtc: iso(-24 * (5 - index)),
    result,
    score:
      result === 'W'
        ? { for: 2, against: 0 }
        : result === 'D'
          ? { for: 1, against: 1 }
          : { for: 0, against: 2 },
  }));
}

const last5Stats = (home: number | null, away: number | null, id: string, label: string, unit?: string): StatRow => ({
  id,
  label,
  period: 'Last 5 league matches',
  unit,
  home,
  away,
});

export const COMPETITIONS = [
  { id: 'epl', name: 'Premier League' },
  { id: 'laliga', name: 'La Liga' },
  { id: 'bundesliga', name: 'Bundesliga' },
  { id: 'seriea', name: 'Serie A' },
  { id: 'ucl', name: 'UEFA Champions League' },
  { id: 'championship', name: 'Championship' },
  { id: 'eredivisie', name: 'Eredivisie' },
  { id: 'primeira', name: 'Primeira Liga' },
] as const;

export function buildDemoCatalog(): MatchBundle[] {
  return [
    {
      match: {
        id: 'ars-che',
        competition: COMPETITIONS[0],
        home: { id: 'ars', name: 'Arsenal' },
        away: { id: 'che', name: 'Chelsea' },
        kickoffUtc: iso(3),
        status: 'scheduled',
        updatedAt: iso(-1),
        venue: 'Emirates Stadium',
      },
      prediction: {
        matchId: 'ars-che',
        probabilities: { home: 0.52, draw: 0.26, away: 0.22 },
        predictedOutcome: 'home',
        generatedAt: iso(-2),
        modelVersion: 'demo-1x2-0.1',
        isDemo: true,
        factors: [
          {
            label: 'Recent home form',
            explanation: 'Arsenal’s last five home league matches include four wins and one draw.',
            source: 'Demo historical table',
          },
          {
            label: 'Scoring pattern',
            explanation: 'Chelsea have scored in four of their last five away matches, which keeps the draw in play.',
            source: 'Demo historical table',
          },
          {
            label: 'Confirmed squad information',
            explanation: 'No confirmed starting XI was supplied for this fixture, so lineup advantage is treated as unknown.',
          },
        ],
      },
      homeForm: form('ars', ['W', 'W', 'D', 'W', 'W']),
      awayForm: form('che', ['L', 'W', 'D', 'L', 'W']),
      stats: [
        last5Stats(1.8, 1.1, 'xg', 'Expected goals', 'xG'),
        last5Stats(14, 11, 'shots', 'Shots'),
        last5Stats(null, 5.2, 'corners', 'Corners'),
      ],
      markets: [
        {
          id: 'ars-che-corners_over',
          market: 'corners_over',
          line: 9.5,
          side: 'over',
          label: 'Over 9.5 corners · 54% model probability',
          probability: 0.54,
          fairOdds: 1.852,
          consensusOdds: 1.8,
          generatedAt: iso(-2),
          modelVersion: 'demo-1x2-0.1',
          isDemo: true,
          factors: [
            {
              label: 'Corners rate',
              explanation:
                'Combined corners expectation 10.4 from Arsenal and Chelsea finished-match samples.',
              source: 'Demo historical table',
            },
          ],
        },
        {
          id: 'ars-che-shots_over',
          market: 'shots_over',
          line: 22.5,
          side: 'over',
          label: 'Over 22.5 shots · 58% model probability',
          probability: 0.58,
          fairOdds: 1.724,
          consensusOdds: 1.67,
          generatedAt: iso(-2),
          modelVersion: 'demo-1x2-0.1',
          isDemo: true,
          factors: [
            {
              label: 'Shots rate',
              explanation: 'Combined shots expectation 25.0 from Arsenal and Chelsea finished-match samples.',
              source: 'Demo historical table',
            },
          ],
        },
      ],
    },
    {
      match: {
        id: 'bha-wol',
        competition: COMPETITIONS[0],
        home: { id: 'bha', name: 'Brighton & Hove Albion' },
        away: { id: 'wol', name: 'Wolverhampton Wanderers' },
        kickoffUtc: iso(6),
        status: 'scheduled',
        updatedAt: iso(-20),
        venue: 'American Express Stadium',
      },
      prediction: {
        matchId: 'bha-wol',
        probabilities: { home: 0.44, draw: 0.28, away: 0.28 },
        predictedOutcome: 'home',
        generatedAt: iso(-20),
        modelVersion: 'demo-1x2-0.1',
        isDemo: true,
        factors: [
          {
            label: 'Home and away split',
            explanation: 'Brighton have taken more points at home than away across the sample of five matches.',
            source: 'Demo historical table',
          },
          {
            label: 'Recent form',
            explanation: 'Wolverhampton’s last five matches include two losses away from home.',
            source: 'Demo historical table',
          },
        ],
      },
      homeForm: form('bha', ['D', 'W', 'L', 'W', 'D']),
      awayForm: form('wol', ['L', 'L', 'D', 'W', 'L']),
      stats: [last5Stats(1.4, 1.0, 'xg', 'Expected goals', 'xG')],
    },
    {
      match: {
        id: 'bar-rma',
        competition: COMPETITIONS[1],
        home: { id: 'bar', name: 'Barcelona' },
        away: { id: 'rma', name: 'Real Madrid' },
        kickoffUtc: iso(0.4),
        status: 'live',
        score: { home: 1, away: 1 },
        minute: 64,
        updatedAt: iso(-0.05),
        venue: 'Spotify Camp Nou',
      },
      prediction: {
        matchId: 'bar-rma',
        probabilities: { home: 0.41, draw: 0.27, away: 0.32 },
        predictedOutcome: 'home',
        generatedAt: iso(-5),
        modelVersion: 'demo-1x2-0.1',
        isDemo: true,
        factors: [
          {
            label: 'Pre-match scoring pattern',
            explanation: 'Both teams averaged more than one goal scored in the last five completed league matches before kickoff.',
            source: 'Demo historical table',
          },
        ],
      },
      homeForm: form('bar', ['W', 'W', 'W', 'D', 'W']),
      awayForm: form('rma', ['W', 'D', 'W', 'W', 'L']),
      stats: [last5Stats(2.1, 1.9, 'xg', 'Expected goals', 'xG')],
    },
    {
      match: {
        id: 'bay-dor',
        competition: COMPETITIONS[2],
        home: { id: 'bay', name: 'Bayern Munich' },
        away: { id: 'dor', name: 'Borussia Dortmund' },
        kickoffUtc: iso(-4),
        status: 'finished',
        score: { home: 3, away: 1 },
        updatedAt: iso(-1),
        venue: 'Allianz Arena',
      },
      prediction: {
        matchId: 'bay-dor',
        probabilities: { home: 0.61, draw: 0.21, away: 0.18 },
        predictedOutcome: 'home',
        generatedAt: iso(-28),
        modelVersion: 'demo-1x2-0.1',
        isDemo: true,
        factors: [
          {
            label: 'Recent form',
            explanation: 'Bayern won four of their last five completed matches before this fixture.',
            source: 'Demo historical table',
          },
        ],
      },
      homeForm: form('bay', ['W', 'W', 'W', 'D', 'W']),
      awayForm: form('dor', ['W', 'L', 'W', 'D', 'L']),
      stats: [last5Stats(2.4, 1.5, 'xg', 'Expected goals', 'xG')],
    },
    {
      match: {
        id: 'int-mil',
        competition: COMPETITIONS[3],
        home: { id: 'int', name: 'Inter' },
        away: { id: 'mil', name: 'Milan' },
        kickoffUtc: iso(-26),
        status: 'finished',
        score: { home: 0, away: 1 },
        updatedAt: iso(-20),
        venue: 'San Siro',
      },
      prediction: {
        matchId: 'int-mil',
        probabilities: { home: 0.38, draw: 0.3, away: 0.32 },
        predictedOutcome: 'home',
        generatedAt: iso(-40),
        modelVersion: 'demo-1x2-0.1',
        isDemo: true,
        factors: [
          {
            label: 'Home performance',
            explanation: 'Inter had the stronger home record in the five-match sample, which produced a home-win pick.',
            source: 'Demo historical table',
          },
        ],
      },
      homeForm: form('int', ['W', 'D', 'W', 'W', 'D']),
      awayForm: form('mil', ['D', 'W', 'L', 'W', 'W']),
      stats: [last5Stats(1.6, 1.4, 'xg', 'Expected goals', 'xG')],
    },
    {
      match: {
        id: 'liv-bourn',
        competition: COMPETITIONS[0],
        home: { id: 'liv', name: 'Liverpool' },
        away: { id: 'bou', name: 'AFC Bournemouth' },
        kickoffUtc: iso(27),
        status: 'scheduled',
        updatedAt: iso(-3),
      },
      prediction: null,
      homeForm: form('liv', ['W', 'W', 'L', 'W', 'W']),
      awayForm: form('bou', ['D', 'L', 'W', 'D', 'L']),
      stats: [last5Stats(2.0, 1.2, 'xg', 'Expected goals', 'xG')],
    },
    {
      match: {
        id: 'psg-city',
        competition: COMPETITIONS[4],
        home: { id: 'psg', name: 'Paris Saint-Germain' },
        away: { id: 'mci', name: 'Manchester City' },
        kickoffUtc: iso(30),
        status: 'postponed',
        updatedAt: iso(-6),
        venue: 'Parc des Princes',
      },
      prediction: {
        matchId: 'psg-city',
        probabilities: { home: 0.36, draw: 0.28, away: 0.36 },
        predictedOutcome: 'draw',
        generatedAt: iso(-8),
        modelVersion: 'demo-1x2-0.1',
        isDemo: true,
        factors: [
          {
            label: 'Uncertainty',
            explanation: 'The fixture is postponed, so the stored pre-match probabilities are not evaluated against a result.',
          },
        ],
      },
      homeForm: form('psg', ['W', 'W', 'W', 'D', 'W']),
      awayForm: form('mci', ['W', 'W', 'D', 'W', 'W']),
      stats: [last5Stats(2.2, 2.0, 'xg', 'Expected goals', 'xG')],
    },
    {
      match: {
        id: 'nap-rom',
        competition: COMPETITIONS[3],
        home: { id: 'nap', name: 'Napoli' },
        away: { id: 'rom', name: 'Roma' },
        kickoffUtc: iso(50),
        status: 'cancelled',
        updatedAt: iso(-10),
      },
      prediction: null,
      homeForm: [],
      awayForm: [],
      stats: [],
    },
    {
      match: {
        id: 'atm-sev',
        competition: COMPETITIONS[1],
        home: { id: 'atm', name: 'Atlético Madrid' },
        away: { id: 'sev', name: 'Sevilla' },
        kickoffUtc: iso(8),
        status: 'scheduled',
        updatedAt: iso(-2),
        venue: 'Cívitas Metropolitano',
      },
      prediction: {
        matchId: 'atm-sev',
        probabilities: { home: 0.5, draw: 0.5, away: 0.5 },
        predictedOutcome: 'home',
        generatedAt: iso(-2),
        isDemo: true,
        factors: [],
      },
      probabilitiesInvalid: true,
      homeForm: form('atm', ['W', 'D', 'W', 'L', 'W']),
      awayForm: form('sev', ['L', 'D', 'L', 'W', 'D']),
      stats: [last5Stats(1.3, null, 'xg', 'Expected goals', 'xG')],
    },
    {
      match: {
        id: 'lei-uni',
        competition: COMPETITIONS[2],
        home: { id: 'lei', name: 'RB Leipzig' },
        away: { id: 'uni', name: 'Union Berlin' },
        kickoffUtc: iso(10),
        status: 'scheduled',
        updatedAt: iso(-1),
      },
      prediction: null,
      withheldReason:
        'This selection was withheld because market odds were unusually long versus the model.',
      homeForm: form('lei', ['W', 'W', 'W', 'W', 'W']),
      awayForm: form('uni', ['L', 'D', 'L', 'L', 'D']),
      stats: [last5Stats(2.0, 0.8, 'xg', 'Expected goals', 'xG')],
    },
  ];
}

export function buildDemoCampaigns(): Campaign[] {
  return [
    {
      id: 'campaign-demo',
      name: '2.00 odds rollover · 7 days',
      status: 'live',
      days: 3,
      oddsMin: 1.7,
      oddsMax: 2.4,
      targetOdds: 2,
      currentDayIndex: 1,
      legs: [
        {
          dayIndex: 1,
          matchId: 'ars-che',
          label: 'Arsenal vs Chelsea · Arsenal',
          market: '1x2',
          probability: 0.52,
          fairOdds: 1.92,
          status: 'pending',
          kickoffUtc: iso(3),
        },
        {
          dayIndex: 2,
          matchId: 'bha-wol',
          label: 'Brighton & Hove Albion vs Wolverhampton Wanderers · Brighton & Hove Albion',
          market: '1x2',
          probability: 0.44,
          fairOdds: 2.27,
          status: 'pending',
          kickoffUtc: iso(6),
        },
        {
          dayIndex: 3,
          matchId: 'atm-sev',
          label: 'Atlético Madrid vs Sevilla · Atlético Madrid',
          market: '1x2',
          probability: 0.5,
          fairOdds: 2.0,
          status: 'pending',
          kickoffUtc: iso(8),
        },
      ],
    },
  ];
}
