/** Pure helpers for the campaign builder: input rules and the request payload. */

export const MIN_TARGET = 1.2;
export const MAX_TARGET = 50;
export const MIN_DAYS = 1;
export const MAX_DAYS = 30;
/** Plain-language labels; the API still calls these validated / unvalidated. */
export const COPY = {
  tested: 'Tested on past results',
  early: 'Early estimate',
  earlyHint: 'Not enough past results to trust yet',
  toggleLabel: 'Include early estimates (corners, shots)',
  toggleHint:
    "These markets don't have enough past results to test properly, so their probabilities are rough. Off by default.",
  valuePasses: 'Good value at this price',
  valueFails: 'No clear value at this price',
} as const;

export type PickBasis = 'market' | 'market+model' | 'model_only';

type BasisItem = { basis?: string; validated?: boolean };

/** What a probability is made of, in plain words. Anything unknown reads as an early estimate. */
export function basisLabel(item: BasisItem): { label: string; tone: 'good' | 'warn' | 'neutral' } {
  if (item.basis === 'market+model') {
    return { label: 'Bookmaker + our model', tone: 'good' };
  }
  if (item.basis === 'market') {
    return { label: 'Bookmaker implied', tone: 'neutral' };
  }
  return { label: `${COPY.early}: ${COPY.earlyHint}`, tone: 'warn' };
}

/** What the percentage is, as a phrase: "72% <chanceWord>". Unknown reads as our model's estimate. */
export function chanceWord(basis?: string): string {
  if (basis === 'market') return 'implied by the bookmaker price';
  if (basis === 'market+model') return 'implied by the bookmaker price, adjusted by our model';
  return 'model probability';
}

/** True when the chance comes from the bookmaker price (with or without a model adjustment). */
export function isBookmakerBacked(item: BasisItem): boolean {
  return item.basis === 'market' || item.basis === 'market+model';
}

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

/** One line saying why Start is off, or null when it is on. */
export function startBlockReason(
  targetError: string | null,
  markets: MarketFamily[],
  includeEarly: boolean,
): string | null {
  if (targetError) return targetError;
  if (markets.length > 0 && markets.every((id) => MARKET_FAMILIES.find((f) => f.id === id)?.thin) && !includeEarly) {
    return `Corners and shots are early estimates. Turn on "${COPY.toggleLabel}" or pick another market.`;
  }
  return null;
}
