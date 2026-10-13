/** Pure helpers for the campaign builder: input rules and the request payload. */

export const MIN_TARGET = 1.2;
export const MAX_TARGET = 50;
export const MIN_DAYS = 1;
export const MAX_DAYS = 30;
export const QUICK_TARGETS = [1.5, 1.8, 2, 2.5, 3, 5, 10];

export type MarketFamily = '1x2' | 'goals' | 'btts' | 'corners' | 'shots';

export const MARKET_FAMILIES: Array<{ id: MarketFamily; label: string; thin: boolean }> = [
  { id: '1x2', label: '1X2', thin: false },
  { id: 'goals', label: 'Goals totals', thin: false },
  { id: 'btts', label: 'Both teams to score', thin: false },
  { id: 'corners', label: 'Corners', thin: true },
  { id: 'shots', label: 'Shots', thin: true },
];

export function parseTarget(text: string): { value: number | null; error: string | null } {
  const cleaned = text.trim().replace(',', '.');
  if (!cleaned) return { value: null, error: 'Enter a target between 1.20 and 50.00.' };
  if (!/^\d+(\.\d{0,2})?$/.test(cleaned)) {
    return { value: null, error: 'Use a decimal number such as 2.50.' };
  }
  const value = Number(cleaned);
  if (value < MIN_TARGET || value > MAX_TARGET) {
    return {
      value: null,
      error: `Target must be between ${MIN_TARGET.toFixed(2)} and ${MAX_TARGET.toFixed(2)}.`,
    };
  }
  return { value: Math.round(value * 100) / 100, error: null };
}

export function clampDays(days: number): number {
  if (!Number.isFinite(days)) return MIN_DAYS;
  return Math.min(MAX_DAYS, Math.max(MIN_DAYS, Math.round(days)));
}

export type BuilderChoices = {
  target: number;
  days: number;
  timeZone: string;
  markets: MarketFamily[];
  competitions: string[];
  pinnedMatchIds: string[];
  includeUnvalidated: boolean;
};

export type CampaignRequest = {
  targetOdds: number;
  days: number;
  timeZone: string;
  allowedMarkets?: MarketFamily[];
  allowedCompetitions?: string[];
  pinnedMatchIds?: string[];
  includeUnvalidated: boolean;
};

/** Corners and shots only count when the user switched on unvalidated markets. */
export function buildRequest(choices: BuilderChoices): CampaignRequest {
  const request: CampaignRequest = {
    targetOdds: choices.target,
    days: clampDays(choices.days),
    timeZone: choices.timeZone,
    includeUnvalidated: choices.includeUnvalidated,
  };
  if (choices.markets.length) request.allowedMarkets = [...choices.markets];
  if (choices.competitions.length) request.allowedCompetitions = [...choices.competitions];
  if (choices.pinnedMatchIds.length) request.pinnedMatchIds = [...choices.pinnedMatchIds];
  return request;
}

/** Whether the chosen markets include one the model cannot validate yet. */
export function usesThinMarket(markets: MarketFamily[]): boolean {
  return markets.some((id) => MARKET_FAMILIES.find((family) => family.id === id)?.thin);
}
