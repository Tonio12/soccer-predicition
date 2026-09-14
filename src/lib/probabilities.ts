import type { Outcome } from '@/src/types/football';

const SUM_TOLERANCE = 0.01;

export function areProbabilitiesValid(p?: {
  home: number;
  draw: number;
  away: number;
}): p is { home: number; draw: number; away: number } {
  if (!p) return false;
  const values = [p.home, p.draw, p.away];
  if (values.some((value) => !Number.isFinite(value) || value < 0 || value > 1)) {
    return false;
  }
  const sum = p.home + p.draw + p.away;
  return Math.abs(sum - 1) <= SUM_TOLERANCE;
}

/** Largest-remainder percents so the labeled values always add to 100. */
export function displayPercents(p: { home: number; draw: number; away: number }): {
  home: number;
  draw: number;
  away: number;
} {
  const keys: Outcome[] = ['home', 'draw', 'away'];
  const raw = keys.map((key) => p[key] * 100);
  const floors = raw.map((value) => Math.floor(value));
  let remaining = 100 - floors.reduce((sum, value) => sum + value, 0);
  const order = raw
    .map((value, index) => ({ index, fraction: value - floors[index] }))
    .sort((a, b) => b.fraction - a.fraction);

  for (const item of order) {
    if (remaining <= 0) break;
    floors[item.index] += 1;
    remaining -= 1;
  }

  return { home: floors[0], draw: floors[1], away: floors[2] };
}

export function outcomeLabel(outcome: Outcome): string {
  if (outcome === 'home') return 'Home win';
  if (outcome === 'away') return 'Away win';
  return 'Draw';
}

/** Decimal odds implied by the model probability (`1 / p`). Not a bookmaker price. */
export function modelOdds(probability: number): number {
  if (!Number.isFinite(probability) || probability <= 0) return 0;
  return 1 / probability;
}

export function formatModelOdds(probability: number): string {
  const odds = modelOdds(probability);
  if (odds <= 0) return '—';
  return odds.toFixed(2);
}

export function predictionSummaryCopy(outcome: Outcome, percent: number): string {
  return `${outcomeLabel(outcome)} · ${percent}% model probability`;
}

export function modelPickCopy(name: string, percent: number): string {
  return `${name} · ${percent}% model probability`;
}

export function bookmakerPriceCopy(book: string, odds: number): string {
  return `${book} ${odds.toFixed(2)}`;
}

export function bookmakerPickCopy(
  book: string,
  odds: number,
  teamName: string,
): string {
  return `${teamName} · ${book} ${odds.toFixed(2)}`;
}

export function hasVisiblePick(bundle: {
  prediction: { probabilities: { home: number; draw: number; away: number }; predictedOutcome?: string } | null;
  probabilitiesInvalid?: boolean;
  withheldReason?: string | null;
  bookmakerOdds?: { home: number; draw: number; away: number } | null;
}): boolean {
  if (
    bundle.prediction &&
    !bundle.probabilitiesInvalid &&
    areProbabilitiesValid(bundle.prediction.probabilities)
  ) {
    return true;
  }
  if (bundle.withheldReason) return true;
  if (bundle.bookmakerOdds) return true;
  return false;
}

export function actualOutcome(score?: { home: number; away: number }): Outcome | null {
  if (!score) return null;
  if (score.home > score.away) return 'home';
  if (score.away > score.home) return 'away';
  return 'draw';
}
