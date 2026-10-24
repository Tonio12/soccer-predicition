from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class TeamRef(BaseModel):
    id: str
    name: str
    crestUrl: str | None = None


class CompetitionRef(BaseModel):
    id: str
    name: str


class Score(BaseModel):
    home: int
    away: int


class MatchOut(BaseModel):
    id: str
    competition: CompetitionRef
    home: TeamRef
    away: TeamRef
    kickoffUtc: str
    status: str
    score: Score | None = None
    minute: int | None = None
    updatedAt: str
    venue: str | None = None


class FactorOut(BaseModel):
    label: str
    explanation: str
    source: str | None = None


class Probabilities(BaseModel):
    home: float
    draw: float
    away: float


class PredictionOut(BaseModel):
    featureCoverage: dict | None = None
    evaluationMode: str = "baseline"
    forecastId: int | None = None
    rawProbabilities: dict[str, float] | None = None
    marketProbabilities: dict[str, float] | None = None
    dataCutoff: str | None = None
    validated: bool = False
    basis: str = "model_only"
    matchId: str
    probabilities: Probabilities
    predictedOutcome: str
    generatedAt: str
    modelVersion: str | None = None
    factors: list[FactorOut] = Field(default_factory=list)
    isDemo: bool = False


class EvidenceSideOut(BaseModel):
    matches: int
    h2hMatches: int = 0
    fields: dict[str, int] = Field(default_factory=dict)


class EvidenceCoverageOut(BaseModel):
    mode: str | None = None
    cutoff: str | None = None
    home: EvidenceSideOut
    away: EvidenceSideOut


class SampleProjectionOut(BaseModel):
    id: str
    label: str
    home: float
    away: float
    sampleMatches: int = 0


class CandidateOut(BaseModel):
    market: str
    family: str
    selection: str
    label: str
    probability: float
    quotedOdds: float | None = None
    book: str | None = None
    status: str
    reason: str | None = None
    isProMarket: bool = False
    validated: bool = False
    basis: str = "model_only"


class HeadlinePickOut(BaseModel):
    market: str
    family: str
    selection: str
    label: str
    probability: float
    quotedOdds: float | None = None
    book: str | None = None
    isProMarket: bool = False
    validated: bool = False
    basis: str = "model_only"


class FormItemOut(BaseModel):
    id: str
    opponent: str
    dateUtc: str
    result: str
    score: dict[str, int] | None = None


class HeadToHeadMeetingOut(BaseModel):
    fixtureId: str | None = None
    kickoffUtc: str
    competition: str | None = None
    homeName: str
    awayName: str
    homeGoals: int
    awayGoals: int
    totalGoals: int


class HeadToHeadOut(BaseModel):
    source: str | None = None
    meetings: list[HeadToHeadMeetingOut] = Field(default_factory=list)
    under15Hits: int | None = None
    meetingsUsed: int | None = None


class EvidenceLayersOut(BaseModel):
    summary: str | None = None
    supportWeight: float | None = None
    h2hWeight: float | None = None
    supportSkipped: str | None = None
    h2hSkipped: str | None = None
    h2hConflict: str | None = None
    baselineTip: str | None = None


class StatRowOut(BaseModel):
    id: str
    label: str
    period: str
    unit: str | None = None
    home: float | str | None = None
    away: float | str | None = None


class BookmakerOddsOut(BaseModel):
    book: str
    home: float
    draw: float
    away: float


class StakeDoubleLegOut(BaseModel):
    matchId: str
    label: str
    selection: str
    market: str
    book: str
    odds: float
    modelP: float | None = None
    kickoffUtc: str | None = None


class BookingCodeOut(BaseModel):
    book: str = "SportyBet"
    country: str = "ng"
    code: str | None = None
    shareUrl: str | None = None
    status: str = "pending"
    note: str


class StakeDoubleOut(BaseModel):
    book: str
    targetOdds: float = 2.0
    combinedOdds: float
    status: str = "open"
    dayKey: str | None = None
    campaignDayIndex: int | None = None
    campaignDays: int | None = None
    sportybet: BookingCodeOut | None = None
    legs: list[StakeDoubleLegOut] = Field(default_factory=list)


class WeekendSlipOut(BaseModel):
    id: str
    title: str
    dayKeys: list[str] = Field(default_factory=list)
    book: str
    combinedOdds: float
    combinedProbability: float
    probabilityAssumption: str
    minimumProbability: float = 0.70
    status: str = "open"
    note: str
    legs: list[StakeDoubleLegOut] = Field(default_factory=list)


class WeekendBoardOut(BaseModel):
    saturday: WeekendSlipOut | None = None
    sunday: WeekendSlipOut | None = None
    weekend: WeekendSlipOut | None = None
    note: str


class MarketOut(BaseModel):
    id: str
    market: str
    line: float
    side: str
    label: str
    probability: float
    fairOdds: float
    consensusOdds: float | None = None
    generatedAt: str
    modelVersion: str | None = None
    factors: list[FactorOut] = Field(default_factory=list)
    isDemo: bool = False


class SameGameLegOut(BaseModel):
    market: str
    selection: str
    label: str
    probability: float
    quotedOdds: float
    book: str


class SameGameBuilderOut(BaseModel):
    label: str
    probability: float
    quotedOdds: float
    book: str
    note: str
    legs: list[SameGameLegOut] = Field(default_factory=list)


class MatchBundleOut(BaseModel):
    match: MatchOut
    prediction: PredictionOut | None = None
    probabilitiesInvalid: bool = False
    withheldReason: str | None = None
    bookmakerOdds: BookmakerOddsOut | None = None
    homeForm: list[FormItemOut] = Field(default_factory=list)
    awayForm: list[FormItemOut] = Field(default_factory=list)
    stats: list[StatRowOut] = Field(default_factory=list)
    markets: list[MarketOut] = Field(default_factory=list)
    evidenceCoverage: EvidenceCoverageOut | None = None
    sampleProjections: list[SampleProjectionOut] = Field(default_factory=list)
    headToHead: HeadToHeadOut | None = None
    evidenceLayers: EvidenceLayersOut | None = None
    candidates: list[CandidateOut] = Field(default_factory=list)
    headlinePick: HeadlinePickOut | None = None
    sameGameBuilder: SameGameBuilderOut | None = None


class CampaignLegOut(BaseModel):
    validated: bool = False
    basis: str = "model_only"
    selection: str | None = None
    book: str | None = None
    forecastId: int | None = None
    quoteId: int | None = None
    publishedAt: str | None = None
    probabilityLower: float | None = None
    quotedOdds: float | None = None
    dayIndex: int
    matchId: str
    label: str
    market: str
    probability: float
    fairOdds: float
    status: str
    kickoffUtc: str | None = None


class CampaignDayOut(BaseModel):
    combinedProbability: float | None = None
    probabilityAssumption: str = (
        "Independent match outcomes; not a guarantee or confidence interval"
    )
    dayIndex: int
    date: str
    status: str
    combinedOdds: float | None = None
    book: str | None = None
    sportybet: BookingCodeOut | None = None
    legs: list[CampaignLegOut] = Field(default_factory=list)


CAMPAIGN_FAMILIES = ("1x2", "btts", "goals", "corners", "shots")


class CampaignCreateIn(BaseModel):
    targetOdds: float = Field(ge=1.2, le=50)
    days: int = Field(ge=1, le=30)
    timeZone: str = "UTC"
    # Everything below is optional; leaving it out keeps the earlier behaviour.
    allowedMarkets: list[str] | None = None
    allowedCompetitions: list[str] | None = None
    pinnedMatchIds: list[str] | None = None
    includeUnvalidated: bool = False

    @field_validator("allowedMarkets")
    @classmethod
    def known_markets(cls, value):
        unknown = sorted(set(value or []) - set(CAMPAIGN_FAMILIES))
        if unknown:
            raise ValueError(f"unknown markets: {', '.join(unknown)}")
        return value


class CampaignOut(BaseModel):
    id: str
    name: str
    status: str
    days: int
    oddsMin: float
    oddsMax: float
    targetOdds: float = 2.0
    startDate: str | None = None
    currentDayIndex: int = 1
    combinedOdds: float | None = None
    book: str | None = None
    legs: list[CampaignLegOut]
    track: list[CampaignDayOut] = Field(default_factory=list)


class PlanOut(BaseModel):
    id: str
    name: str
    summary: str
    includes: list[str]


class CatalogOut(BaseModel):
    source: str
    usingDemo: bool
    generatedAt: datetime | None = None
    bundles: list[MatchBundleOut]
    stakeDouble: StakeDoubleOut | None = None
    campaign: CampaignOut | None = None
    weekendBoard: WeekendBoardOut | None = None


class HealthOut(BaseModel):
    ok: bool
    database: bool
    matchCount: int
    predictionCount: int
    modelVersion: str
    warmup: str = "idle"
    odds: dict | None = None
    stats: dict | None = None
