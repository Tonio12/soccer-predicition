"""Canonical regulation-time markets. Unsupported settlement types fail closed."""

from dataclasses import dataclass
import math
import re

COUNT_FAMILIES = (
    "goals",
    "corners",
    "shots",
    "shots_on_target",
    "goal_kicks",
    "saves",
    "offsides",
)
STAT_FAMILIES = tuple(family for family in COUNT_FAMILIES if family != "goals") + ("xg",)


def is_stat_family(family: str) -> bool:
    return family in STAT_FAMILIES


@dataclass(frozen=True)
class MarketSpec:
    family: str
    scope: str = "total"
    line: float | None = None

    @property
    def outcomes(self):
        if self.family == "1x2" or self.scope == "most":
            return ("home", "draw", "away")
        if self.family == "btts":
            return ("yes", "no")
        return ("over", "under")


def parse_market(market: str) -> MarketSpec | None:
    if market in {"1x2", "btts"}:
        return MarketSpec(market)
    if market in {"shots_most", "corners_most"}:
        family = "shots" if market.startswith("shots") else "corners"
        return MarketSpec(family, "most")
    family_pattern = "|".join(COUNT_FAMILIES)
    match = re.fullmatch(
        rf"({family_pattern})(?:_(home|away))?_ou_(\d+(?:\.\d+)?)",
        market,
    )
    if not match:
        return None
    family, scope, raw_line = match.groups()
    line = float(raw_line)
    # Quarter/integer Asian lines require push/half-win contracts; never treat as binary.
    if not math.isfinite(line) or line < 0.5 or line > 100 or line % 1 != 0.5:
        return None
    return MarketSpec(family, scope or "total", line)


def is_team_corners_win(market: str, selection: str) -> bool:
    """True for home/away most-corners, not the total over/under."""
    return market == "corners_most" and selection in {"home", "away"}


def is_pro_market(market: str) -> bool:
    spec = parse_market(market)
    return bool(spec and spec.family not in {"1x2", "btts", "goals"})


def market_label(market: str, selection: str) -> str:
    spec = parse_market(market)
    if not spec:
        return market
    if market == "1x2":
        return {"home": "Home win", "draw": "Draw", "away": "Away win"}[selection]
    if market == "btts":
        return (
            "Both teams to score" if selection == "yes" else "Both teams to score: no"
        )
    if spec.scope == "most":
        noun = "shots" if spec.family == "shots" else "corners"
        if selection == "draw":
            return f"Most {noun}: draw"
        if noun == "corners":
            return f"{'Home' if selection == 'home' else 'Away'} to win corners"
        return f"Most {noun}: {selection}"
    family = spec.family.replace("_", " ")
    if spec.scope == "total":
        return f"{selection.title()} {spec.line:g} {family}"
    return f"{spec.scope.title()} {family} {selection} {spec.line:g}"
