import { buildDemoCatalog } from './demo';
import type { MatchBundle, StakeDouble } from '../types/football';

/** A coherent, explicitly fictional combination for the offline demo experience. */
export function buildHomeDemo(): { bundles: MatchBundle[]; combination: StakeDouble } {
  const bundles = buildDemoCatalog();
  const generatedAt = new Date().toISOString();
  const fixtures = [
    { id: 'ars-che', home: 'Arsenal', away: 'Chelsea', homeId: 'ars', awayId: 'che', competition: 'Premier League', competitionId: 'epl', label: 'Arsenal over 3.5 corners', market: 'team_corners_over', line: 3.5, p: 0.82, odds: 1.25, evidence: 'Hit in 9/10 home games' },
    { id: 'liv-bha', home: 'Liverpool', away: 'Brighton', homeId: 'liv', awayId: 'bha', competition: 'Premier League', competitionId: 'epl', label: 'Liverpool over 9.5 team shots', market: 'team_shots_over', line: 9.5, p: 0.80, odds: 1.28, evidence: 'Hit in 8/10 home games' },
    { id: 'int-nap', home: 'Inter', away: 'Napoli', homeId: 'int', awayId: 'nap', competition: 'Serie A', competitionId: 'seriea', label: 'Inter over 3.5 goal kicks', market: 'team_goal_kicks_over', line: 3.5, p: 0.83, odds: 1.25, evidence: 'Hit in 9/10 home games' },
  ];
  fixtures.forEach((f, index) => {
    let bundle = bundles.find((item) => item.match.id === f.id);
    if (!bundle) {
      bundle = {
        match: { id: f.id, home: { id: f.homeId, name: f.home }, away: { id: f.awayId, name: f.away }, competition: { id: f.competitionId, name: f.competition }, kickoffUtc: new Date(Date.now() + (index + 3) * 3600000).toISOString(), status: 'scheduled', updatedAt: generatedAt },
        prediction: null, homeForm: [], awayForm: [], stats: [], markets: [],
      } satisfies MatchBundle;
      bundles.push(bundle);
    }
    bundle.markets = [{ id: `${f.id}-${f.market}`, market: f.market, label: f.label, line: f.line, side: 'home_over', probability: f.p, fairOdds: 1 / f.p, consensusOdds: f.odds, generatedAt, isDemo: true, modelVersion: 'illustrative-demo', factors: [{ label: 'Illustrative historical sample', explanation: `${f.evidence}. This is fictional demonstration data, not a measured model result.`, source: 'Demo sample' }] }, ...(bundle.markets ?? [])];
  });
  return {
    bundles,
    combination: { book: 'Demo prices', targetOdds: 2, combinedOdds: 2, status: 'open', legs: fixtures.map((f) => ({ matchId: f.id, label: f.label, selection: f.label, market: f.market, book: 'Demo prices', odds: f.odds, modelP: f.p, evidence: f.evidence })) },
  };
}
