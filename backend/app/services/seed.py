from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import Competition, Match, MatchStat, Team
from app.services.poisson import refresh_predictions

COMPETITIONS = [
    ("epl", "Premier League"),
    ("laliga", "La Liga"),
    ("bundesliga", "Bundesliga"),
    ("seriea", "Serie A"),
    ("ucl", "UEFA Champions League"),
    ("championship", "Championship"),
    ("eredivisie", "Eredivisie"),
    ("primeira", "Primeira Liga"),
]

TEAMS = [
    ("ars", "Arsenal"),
    ("che", "Chelsea"),
    ("bha", "Brighton & Hove Albion"),
    ("wol", "Wolverhampton Wanderers"),
    ("liv", "Liverpool"),
    ("bou", "AFC Bournemouth"),
    ("bar", "Barcelona"),
    ("rma", "Real Madrid"),
    ("atm", "Atlético Madrid"),
    ("sev", "Sevilla"),
    ("bay", "Bayern Munich"),
    ("dor", "Borussia Dortmund"),
    ("lei", "RB Leipzig"),
    ("uni", "Union Berlin"),
    ("int", "Inter"),
    ("mil", "Milan"),
    ("nap", "Napoli"),
    ("rom", "Roma"),
    ("psg", "Paris Saint-Germain"),
    ("mci", "Manchester City"),
]


def _upsert_team(db: Session, team_id: str, name: str) -> None:
    row = db.get(Team, team_id)
    if row:
        row.name = name
    else:
        db.add(Team(id=team_id, name=name))


def seed_if_empty(db: Session) -> bool:
    if db.query(Match).count() > 0:
        return False

    now = datetime.now(timezone.utc)

    for competition_id, name in COMPETITIONS:
        db.add(Competition(id=competition_id, name=name, provider="bootstrap"))
    for team_id, name in TEAMS:
        _upsert_team(db, team_id, name)
    db.flush()

    history = [
        ("h1", "epl", "ars", "bha", -900, (3, 1), (18, 7), (8, 2)),
        ("h2", "epl", "che", "wol", -860, (2, 1), (14, 9), (6, 4)),
        ("h3", "epl", "liv", "ars", -820, (1, 2), (12, 11), (5, 5)),
        ("h4", "epl", "wol", "liv", -780, (0, 2), (8, 16), (3, 7)),
        ("h5", "epl", "bha", "che", -740, (1, 1), (10, 10), (4, 5)),
        ("h6", "epl", "ars", "wol", -700, (2, 0), (15, 6), (7, 2)),
        ("h7", "epl", "bou", "ars", -660, (1, 3), (9, 17), (3, 8)),
        ("h8", "epl", "che", "liv", -620, (1, 2), (11, 13), (4, 6)),
        ("h9", "laliga", "bar", "sev", -880, (4, 1), (20, 6), (9, 2)),
        ("h10", "laliga", "rma", "atm", -840, (2, 1), (14, 8), (7, 3)),
        ("h11", "laliga", "atm", "bar", -800, (1, 1), (9, 12), (4, 6)),
        ("h12", "laliga", "sev", "rma", -760, (0, 2), (7, 15), (2, 8)),
        ("h13", "laliga", "bar", "rma", -720, (2, 2), (13, 13), (5, 5)),
        ("h14", "laliga", "atm", "sev", -680, (2, 0), (12, 7), (6, 3)),
        ("h15", "bundesliga", "bay", "uni", -870, (3, 0), (19, 5), (8, 1)),
        ("h16", "bundesliga", "dor", "lei", -830, (2, 2), (14, 14), (6, 6)),
        ("h17", "bundesliga", "lei", "bay", -790, (1, 3), (10, 16), (3, 7)),
        ("h18", "bundesliga", "uni", "dor", -750, (0, 1), (8, 12), (4, 5)),
        ("h19", "bundesliga", "bay", "dor", -710, (4, 2), (18, 11), (7, 4)),
        ("h20", "seriea", "int", "rom", -850, (2, 0), (13, 6), (6, 3)),
        ("h21", "seriea", "mil", "nap", -810, (1, 0), (11, 9), (5, 4)),
        ("h22", "seriea", "nap", "int", -770, (1, 1), (10, 10), (4, 5)),
        ("h23", "seriea", "rom", "mil", -730, (0, 2), (8, 14), (3, 6)),
        ("h24", "seriea", "int", "mil", -690, (1, 1), (12, 11), (5, 5)),
        ("h25", "ucl", "psg", "bay", -640, (1, 2), (11, 14), (4, 6)),
        ("h26", "ucl", "mci", "rma", -600, (3, 2), (16, 10), (7, 4)),
        ("h27", "ucl", "bar", "mci", -560, (2, 2), (12, 13), (5, 6)),
        ("h28", "ucl", "psg", "ars", -520, (1, 1), (10, 12), (4, 5)),
    ]

    upcoming = [
        ("ars-che", "epl", "ars", "che", 3, "scheduled", None, "Emirates Stadium"),
        ("bha-wol", "epl", "bha", "wol", 6, "scheduled", None, "American Express Stadium"),
        ("bar-rma", "laliga", "bar", "rma", 0.4, "live", (1, 1), "Spotify Camp Nou"),
        ("bay-dor", "bundesliga", "bay", "dor", -4, "finished", (3, 1), "Allianz Arena"),
        ("int-mil", "seriea", "int", "mil", -26, "finished", (0, 1), "San Siro"),
        ("liv-bourn", "epl", "liv", "bou", 27, "scheduled", None, None),
        ("psg-city", "ucl", "psg", "mci", 30, "postponed", None, "Parc des Princes"),
        ("nap-rom", "seriea", "nap", "rom", 50, "cancelled", None, None),
        ("atm-sev", "laliga", "atm", "sev", 8, "scheduled", None, "Cívitas Metropolitano"),
        ("lei-uni", "bundesliga", "lei", "uni", 10, "scheduled", None, None),
    ]

    for match_id, competition_id, home, away, hours, score, shots, corners in history:
        match = Match(
            id=match_id,
            competition_id=competition_id,
            home_team_id=home,
            away_team_id=away,
            kickoff_utc=now + timedelta(hours=hours),
            status="finished",
            home_score=score[0],
            away_score=score[1],
            updated_at=now + timedelta(hours=hours + 2),
            provider="bootstrap",
        )
        db.add(match)
        db.flush()
        db.add(MatchStat(match_id=match.id, team_id=home, shots=shots[0], corners=corners[0], shots_on_target=shots[0] * 0.4))
        db.add(MatchStat(match_id=match.id, team_id=away, shots=shots[1], corners=corners[1], shots_on_target=shots[1] * 0.35))

    for match_id, competition_id, home, away, hours, status, score, venue in upcoming:
        match = Match(
            id=match_id,
            competition_id=competition_id,
            home_team_id=home,
            away_team_id=away,
            kickoff_utc=now + timedelta(hours=hours),
            status=status,
            home_score=None if score is None else score[0],
            away_score=None if score is None else score[1],
            minute=64 if status == "live" else None,
            venue=venue,
            updated_at=now - timedelta(hours=20 if match_id == "bha-wol" else 1),
            provider="bootstrap",
        )
        db.add(match)

    db.commit()
    refresh_predictions(db, is_demo=True, full=True)
    return True
