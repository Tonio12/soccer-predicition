import { dateKeyInZone } from '@/src/lib/datetime';
import type { MatchBundle, MatchStatus } from '@/src/types/football';

export function filterBundles(
  bundles: MatchBundle[],
  options: {
    dateKey?: string;
    query?: string;
    leagueIds?: string[];
    statuses?: MatchStatus[];
    timeZone: string;
    favoriteCompetitionIds?: string[];
  },
): MatchBundle[] {
  const query = options.query?.trim().toLowerCase() ?? '';
  return bundles.filter((bundle) => {
    const { match } = bundle;
    if (
      options.dateKey &&
      match.status !== 'live' &&
      dateKeyInZone(match.kickoffUtc, options.timeZone) !== options.dateKey
    ) {
      return false;
    }
    if (options.leagueIds?.length && !options.leagueIds.includes(match.competition.id)) {
      return false;
    }
    if (options.favoriteCompetitionIds?.length && !options.favoriteCompetitionIds.includes(match.competition.id)) {
      return false;
    }
    if (options.statuses?.length && !options.statuses.includes(match.status)) {
      return false;
    }
    if (!query) return true;
    return (
      match.home.name.toLowerCase().includes(query) ||
      match.away.name.toLowerCase().includes(query) ||
      match.competition.name.toLowerCase().includes(query)
    );
  });
}

export function uniqueCompetitions(bundles: MatchBundle[]): Array<{ id: string; name: string }> {
  const map = new Map<string, { id: string; name: string }>();
  for (const bundle of bundles) {
    map.set(bundle.match.competition.id, bundle.match.competition);
  }
  return [...map.values()];
}

export function groupByCompetition(bundles: MatchBundle[]): Array<{ id: string; name: string; bundles: MatchBundle[] }> {
  const map = new Map<string, { id: string; name: string; bundles: MatchBundle[] }>();
  for (const bundle of bundles) {
    const { id, name } = bundle.match.competition;
    const current = map.get(id) ?? { id, name, bundles: [] };
    current.bundles.push(bundle);
    map.set(id, current);
  }
  return [...map.values()];
}

/** Rank fixtures by most-likely priced pick, then kickoff. */
export function rankByHeadlinePick(bundles: MatchBundle[]): MatchBundle[] {
  return [...bundles].sort((left, right) => {
    const leftP = left.headlinePick?.probability;
    const rightP = right.headlinePick?.probability;
    const leftRank = Number.isFinite(leftP) ? (leftP as number) : -1;
    const rightRank = Number.isFinite(rightP) ? (rightP as number) : -1;
    if (rightRank !== leftRank) return rightRank - leftRank;
    return left.match.kickoffUtc.localeCompare(right.match.kickoffUtc);
  });
}

const upcomingStatus = new Set(['scheduled', 'live', 'postponed']);

export function sortSaved(bundles: MatchBundle[]): { upcoming: MatchBundle[]; completed: MatchBundle[] } {
  const upcoming = bundles
    .filter((bundle) => upcomingStatus.has(bundle.match.status))
    .sort((a, b) => a.match.kickoffUtc.localeCompare(b.match.kickoffUtc));
  const completed = bundles
    .filter((bundle) => !upcomingStatus.has(bundle.match.status))
    .sort((a, b) => b.match.kickoffUtc.localeCompare(a.match.kickoffUtc));
  return { upcoming, completed };
}
