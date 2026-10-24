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
  forecastId?: number | null;
  rawProbabilities?: Record<string, number> | null;
  marketProbabilities?: Record<string, number> | null;
  dataCutoff?: string | null;
  validated?: boolean;
  basis?: 'market' | 'market+model' | 'model_only';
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

export type HeadToHeadMeeting = {
  fixtureId?: string | null;
  kickoffUtc: string;
  competition?: string | null;
  homeName: string;
  awayName: string;
  homeGoals: number;
  awayGoals: number;
  totalGoals: number;
};

export type HeadToHead = {
  source?: string | null;
  meetings: HeadToHeadMeeting[];
  under15Hits?: number | null;
  meetingsUsed?: number | null;
};

export type EvidenceLayers = {
  summary?: string | null;
  supportWeight?: number | null;
  h2hWeight?: number | null;
  supportSkipped?: string | null;
  h2hSkipped?: string | null;
  h2hConflict?: string | null;
  baselineTip?: string | null;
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

export type BookingCode = {
  book: string;
  country: string;
  code?: string | null;
  shareUrl?: string | null;
  status: string;
  note: string;
};

export type StakeDouble = {
  book: string;
  targetOdds: number;
  combinedOdds: number;
  status?: 'open' | 'complete' | 'pending';
  dayKey?: string | null;
  campaignDayIndex?: number | null;
  campaignDays?: number | null;
  sportybet?: BookingCode | null;
  legs: StakeDoubleLeg[];
};

export type WeekendSlip = {
  id: string;
  title: string;
  dayKeys: string[];
  book: string;
  combinedOdds: number;
  combinedProbability: number;
  probabilityAssumption: string;
  minimumProbability: number;
  status: string;
  note: string;
  legs: StakeDoubleLeg[];
};

export type WeekendBoard = {
  saturday?: WeekendSlip | null;
  sunday?: WeekendSlip | null;
  weekend?: WeekendSlip | null;
  note: string;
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

export type EvidenceSide = {
  matches: number;
  h2hMatches?: number;
  fields?: Record<string, number>;
};

export type EvidenceCoverage = {
  mode?: string | null;
  cutoff?: string | null;
  home: EvidenceSide;
  away: EvidenceSide;
};

export type SampleProjection = {
  id: string;
  label: string;
  home: number;
  away: number;
  sampleMatches?: number;
};

export type MarketCandidate = {
  market: string;
  family: string;
  selection: string;
  label: string;
  probability: number;
  quotedOdds?: number | null;
  book?: string | null;
  status: 'published' | 'priced' | 'withheld' | 'unpriced' | string;
  reason?: string | null;
  isProMarket?: boolean;
  validated?: boolean;
  basis?: 'market' | 'market+model' | 'model_only';
};

export type HeadlinePick = {
  market: string;
  family: string;
  selection: string;
  label: string;
  probability: number;
  quotedOdds?: number | null;
  book?: string | null;
  isProMarket?: boolean;
  validated?: boolean;
  basis?: 'market' | 'market+model' | 'model_only';
};

export type SameGameBuilderLeg = {
  market: string;
  selection: string;
  label: string;
  probability: number;
  quotedOdds: number;
  book: string;
};

export type SameGameBuilder = {
  label: string;
  probability: number;
  quotedOdds: number;
  book: string;
  note: string;
  legs: SameGameBuilderLeg[];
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
  evidenceCoverage?: EvidenceCoverage | null;
  sampleProjections?: SampleProjection[];
  headToHead?: HeadToHead | null;
  evidenceLayers?: EvidenceLayers | null;
  candidates?: MarketCandidate[];
  headlinePick?: HeadlinePick | null;
  sameGameBuilder?: SameGameBuilder | null;
};

export type CampaignLeg = {
  validated?: boolean;
  basis?: 'market' | 'market+model' | 'model_only';
  selection?: string | null;
  book?: string | null;
  forecastId?: number | null;
  quoteId?: number | null;
  publishedAt?: string | null;
  probabilityLower?: number | null;
  quotedOdds?: number | null;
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
  combinedProbability?: number | null;
  probabilityAssumption?: string;
  dayIndex: number;
  date: string;
  status: string;
  combinedOdds?: number | null;
  book?: string | null;
  sportybet?: BookingCode | null;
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
