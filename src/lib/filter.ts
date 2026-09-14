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

export function groupByCompetition(bundles: MatchBundle[]): Array<{ name: string; bundles: MatchBundle[] }> {
  const map = new Map<string, MatchBundle[]>();
  for (const bundle of bundles) {
    const name = bundle.match.competition.name;
    map.set(name, [...(map.get(name) ?? []), bundle]);
  }
  return [...map.entries()].map(([name, items]) => ({ name, bundles: items }));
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
