from datetime import datetime

from pydantic import BaseModel, Field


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
    matchId: str
    probabilities: Probabilities
    predictedOutcome: str
    generatedAt: str
    modelVersion: str | None = None
    factors: list[FactorOut] = Field(default_factory=list)
    isDemo: bool = False


class FormItemOut(BaseModel):
    id: str
    opponent: str
    dateUtc: str
    result: str
    score: dict[str, int] | None = None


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


class StakeDoubleOut(BaseModel):
    book: str
    targetOdds: float = 2.0
    combinedOdds: float
    status: str = "open"
    dayKey: str | None = None
    campaignDayIndex: int | None = None
    campaignDays: int | None = None
    legs: list[StakeDoubleLegOut] = Field(default_factory=list)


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


class CampaignLegOut(BaseModel):
    dayIndex: int
    matchId: str
    label: str
    market: str
    probability: float
    fairOdds: float
    status: str
    kickoffUtc: str | None = None


class CampaignDayOut(BaseModel):
    dayIndex: int
    date: str
    status: str
    combinedOdds: float | None = None
    book: str | None = None
    legs: list[CampaignLegOut] = Field(default_factory=list)


class CampaignCreateIn(BaseModel):
    targetOdds: float = Field(ge=1.2, le=10)
    days: int = Field(ge=1, le=14)
    timeZone: str = "UTC"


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


class HealthOut(BaseModel):
    ok: bool
    database: bool
    matchCount: int
    predictionCount: int
    modelVersion: str
