import type { MatchBundle, StakeDouble, StakeDoubleLeg } from '../types/football';
import { addDaysKey, todayKey } from './datetime';

export function selectionLabel(leg: StakeDoubleLeg): string {
  if (leg.selection) return leg.selection;
  if (leg.label.includes(' · ')) return leg.label.split(' · ')[1] ?? leg.label;
  return leg.label;
}

/** Validate the entire slip; silently dropping a leg would misrepresent its price. */
export function resolveCombination(combination: StakeDouble | null, bundles: MatchBundle[]) {
  if (!combination || combination.legs.length < 2) return null;
  const seen = new Set<string>();
  const legs = [];
  for (const leg of combination.legs) {
    const bundle = bundles.find((item) => item.match.id === leg.matchId);
    if (
      !bundle ||
      bundle.withheldReason ||
      bundle.probabilitiesInvalid ||
      bundle.match.status === 'postponed' ||
      bundle.match.status === 'cancelled' ||
      leg.book !== combination.book ||
      seen.has(leg.matchId) ||
      !Number.isFinite(leg.odds) ||
      leg.odds <= 1
    ) {
      return null;
    }
    seen.add(leg.matchId);
    legs.push({ leg, bundle });
  }
  const combinedOdds = legs.reduce((product, { leg }) => product * leg.odds, 1);
  if (!Number.isFinite(combinedOdds)) return null;
  return {
    legs,
    combinedOdds,
    book: combination.book,
    targetOdds: combination.targetOdds,
    status: combination.status,
  };
}

export function combinationHeading(
  dayKey: string | null | undefined,
  timeZone: string,
  status?: string | null,
) {
  if (!dayKey) return status === 'complete' ? 'Today’s combination is complete' : 'Today’s combination';
  const today = todayKey(timeZone);
  const tomorrow = addDaysKey(today, 1);
  if (dayKey === today && status === 'complete') return 'Today’s combination is complete';
  if (dayKey === today) return 'Today’s combination';
  if (dayKey === tomorrow) return 'Tomorrow’s combination';
  return 'Next combination';
}

export function marketTitle(market: string) {
  if (market.includes('goal_kick')) return 'Goal kicks';
  if (market.includes('corner')) return 'Corners';
  if (market.includes('shot')) return 'Team shots';
  if (market.includes('btts')) return 'Both teams to score';
  if (market.includes('goal')) return 'Goals';
  if (market === '1x2') return 'Match outcome';
  return market.replaceAll('_', ' ');
}
