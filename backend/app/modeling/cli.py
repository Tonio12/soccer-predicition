"""python -m app.modeling.cli --help; operator tools never expose configured credentials."""

import argparse
import csv
import json
import math
from datetime import datetime
from pathlib import Path

from app.db import SessionLocal, engine
from app.models import FeatureObservation, Match
from app.services.evidence import now_utc, observe_existing_results, utc


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sync = sub.add_parser("sync-statistics")
    sync.add_argument("--limit", type=int, default=30)
    sync.add_argument(
        "--all",
        action="store_true",
        help="Backfill any finished match. Default is only teams in upcoming fixtures.",
    )
    sync.add_argument(
        "--force",
        action="store_true",
        help="Ignore the one-hour provider cooldown from a previous failed request.",
    )
    train = sub.add_parser("train")
    train.add_argument("--competition", required=True)
    train.add_argument(
        "--family",
        choices=["goals", "corners", "shots", "shots_on_target", "goal_kicks", "saves", "offsides"],
        default="goals",
    )
    promote = sub.add_parser("promote")
    promote.add_argument("artifact_id")
    report = sub.add_parser("report")
    report.add_argument("--output", required=True)
    report.add_argument("--lead-minutes", type=int, default=60)
    features = sub.add_parser("import-features")
    features.add_argument("csv_path")
    archive = sub.add_parser("import-archive")
    archive.add_argument("jsonl_path")
    sub.add_parser("refresh")
    walk = sub.add_parser("walk-forward")
    walk.add_argument("--competition", required=True)
    walk.add_argument(
        "--family",
        choices=["goals", "corners", "shots", "shots_on_target", "goal_kicks", "saves", "offsides"],
        default="goals",
    )
    walk.add_argument("--output", required=True)
    rich = sub.add_parser("train-multistat")
    rich.add_argument("--competition", required=True)
    rich.add_argument(
        "--family",
        choices=["goals", "corners", "shots", "shots_on_target", "goal_kicks", "saves", "offsides"],
        default="goals",
    )
    rich.add_argument("--activate", action="store_true")
    sub.add_parser("coverage")
    layers = sub.add_parser(
        "layer-backtest",
        help="Score each pipeline stage as of kickoff; fit and gate the layers.",
    )
    layers.add_argument("--output-dir", required=True)
    layers.add_argument(
        "--before-only",
        action="store_true",
        help="Only measure the current pipeline (writes before.json).",
    )
    layers.add_argument(
        "--config-out",
        help="Where to write the gated layer configuration (after a full run).",
    )
    layers.add_argument(
        "--families", default="goals,corners,shots", help="Comma-separated families."
    )
    args = parser.parse_args()
    with SessionLocal() as db:
        if args.command == "layer-backtest":
            from app.modeling.layer_backtest import write_reports

            result = write_reports(
                db,
                args.output_dir,
                families=tuple(args.families.split(",")),
                before_only=args.before_only,
                config_out=args.config_out,
            )
        elif args.command == "train-multistat":
            from app.modeling.rich_counts import train_reconstructed
            artifact = train_reconstructed(db, args.competition, args.family, args.activate)
            result = {"artifact_id": artifact.id, "active": artifact.promoted, "metrics": artifact.metrics}
        elif args.command == "coverage":
            from app.services.statistics_worker import coverage_report
            result = coverage_report(db)
        elif args.command == "init":
            from app.migrations import initialize_schema

            initialize_schema(engine)
            count = observe_existing_results(db)
            db.commit()
            result = {"observed_existing_results": count}
        elif args.command == "sync-statistics":
            from app.services.statistics_feed import ingest_statistics
            from app.services.match_data import upcoming_team_history_ids

            if args.all:
                result = ingest_statistics(db, args.limit, force=args.force)
                result["scope"] = "all_finished"
            else:
                targets = upcoming_team_history_ids(db)
                result = ingest_statistics(
                    db,
                    args.limit,
                    match_ids=targets["match_ids"],
                    force=args.force,
                )
                result["scope"] = "upcoming_teams"
                result["upcoming_matches"] = len(targets["upcoming"])
                result["teams"] = len(targets["teams"])
                result["history_targets"] = len(targets["match_ids"])
        elif args.command == "walk-forward":
            from app.modeling.walk_forward import walk_forward

            result = walk_forward(db, args.competition, args.family)
            Path(args.output).write_text(
                json.dumps(result, indent=2, allow_nan=False) + "\n"
            )
            result = {
                "report": str(Path(args.output).resolve()),
                "folds": len(result["folds"]),
                "reason": result["reason"],
            }
        elif args.command == "train":
            from app.modeling.training import train_candidate

            artifact = train_candidate(db, args.competition, args.family)
            result = {
                "artifact_id": artifact.id,
                "metrics": artifact.metrics,
                "promoted": False,
            }
        elif args.command == "promote":
            from app.modeling.training import promote

            artifact = promote(db, args.artifact_id)
            result = {"artifact_id": artifact.id, "promoted": artifact.promoted}
        elif args.command == "report":
            from app.modeling.reporting import ledger_report

            if args.lead_minutes < 0:
                raise ValueError("Lead minutes must be nonnegative")
            result = ledger_report(db, args.lead_minutes)
            Path(args.output).write_text(
                json.dumps(result, indent=2, allow_nan=False) + "\n"
            )
            result = {
                "report": str(Path(args.output).resolve()),
                "forecast_count": result["forecast_count"],
            }
        elif args.command == "import-archive":
            from app.modeling.archive import import_archive

            result = {"imported": import_archive(db, args.jsonl_path)}
        elif args.command == "import-features":
            count = 0
            with open(args.csv_path, newline="") as stream:
                for row in csv.DictReader(stream):
                    match = db.get(Match, row["match_id"])
                    at = utc(
                        datetime.fromisoformat(
                            row["available_at"].replace("Z", "+00:00")
                        )
                    )
                    value = float(row["lineup_delta"])
                    if (
                        not match
                        or not math.isfinite(value)
                        or not -1 <= value <= 1
                        or at > now_utc()
                        or at >= utc(match.kickoff_utc)
                        or not row["source"].strip()
                    ):
                        raise ValueError("Invalid timestamped lineup feature")
                    db.add(
                        FeatureObservation(
                            match_id=match.id,
                            available_at=at,
                            source=row["source"],
                            values={"lineup_delta": value},
                        )
                    )
                    count += 1
            db.commit()
            result = {"features_imported": count}
        else:
            from app.services.phase7 import bootstrap_phase7

            result = bootstrap_phase7(db, live_odds=True)
        print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
