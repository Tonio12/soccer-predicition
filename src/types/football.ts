export type MatchStatus = 'scheduled' | 'live' | 'finished' | 'postponed' | 'cancelled';
export type Outcome = 'home' | 'draw' | 'away';
export type FormResult = 'W' | 'D' | 'L';

export type TeamRef = {
  id: string;
  name: string;
  crestUrl?: string;
};

export type Match = {
  id: string;
  competition: { id: string; name: string };
  home: TeamRef;
  away: TeamRef;
  kickoffUtc: string;
  status: MatchStatus;
  score?: { home: number; away: number };
  minute?: number;
  updatedAt: string;
  venue?: string;
};

export type Prediction = {
  matchId: string;
  probabilities: { home: number; draw: number; away: number };
  predictedOutcome: Outcome;
  generatedAt: string;
  modelVersion?: string;
  factors: Array<{ label: string; explanation: string; source?: string }>;
  isDemo: boolean;
  reliability?: { label: string; definition: string };
};

export type FormItem = {
  id: string;
  opponent: string;
  dateUtc: string;
  result: FormResult;
  score?: { for: number; against: number };
};

export type StatRow = {
  id: string;
  label: string;
  period: string;
  unit?: string;
  home?: number | string | null;
  away?: number | string | null;
};

export type BookmakerOdds = {
  book: string;
  home: number;
  draw: number;
  away: number;
};

export type StakeDoubleLeg = {
  matchId: string;
  label: string;
  selection?: string;
  market: string;
  book: string;
  odds: number;
  modelP?: number | null;
  evidence?: string;
  kickoffUtc?: string | null;
};

export type StakeDouble = {
  book: string;
  targetOdds: number;
  combinedOdds: number;
  status?: 'open' | 'complete' | 'pending';
  dayKey?: string | null;
  campaignDayIndex?: number | null;
  campaignDays?: number | null;
  legs: StakeDoubleLeg[];
};

export type MarketSelection = {
  id: string;
  market: string;
  line: number;
  side: string;
  label: string;
  probability: number;
  fairOdds: number;
  consensusOdds?: number | null;
  generatedAt: string;
  modelVersion?: string | null;
  factors: Array<{ label: string; explanation: string; source?: string }>;
  isDemo: boolean;
};

export type MatchBundle = {
  match: Match;
  prediction: Prediction | null;
  probabilitiesInvalid?: boolean;
  withheldReason?: string | null;
  bookmakerOdds?: BookmakerOdds | null;
  homeForm: FormItem[];
  awayForm: FormItem[];
  stats: StatRow[];
  markets?: MarketSelection[];
};

export type CampaignLeg = {
  dayIndex: number;
  matchId: string;
  label: string;
  market: string;
  probability: number;
  fairOdds: number;
  status: string;
  kickoffUtc?: string | null;
};

export type CampaignDay = {
  dayIndex: number;
  date: string;
  status: string;
  combinedOdds?: number | null;
  book?: string | null;
  legs: CampaignLeg[];
};

export type Campaign = {
  id: string;
  name: string;
  status: string;
  days: number;
  oddsMin: number;
  oddsMax: number;
  targetOdds?: number;
  startDate?: string | null;
  currentDayIndex?: number;
  combinedOdds?: number | null;
  book?: string | null;
  legs: CampaignLeg[];
  track?: CampaignDay[];
};

export type PlanId = 'daily' | 'pro';

export type Plan = {
  id: PlanId;
  name: string;
  summary: string;
  includes: string[];
};
