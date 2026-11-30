"""Nightly fight predictions: measure the model on recent fights, retrain it
on all fights, and score the upcoming ones. Runs after `dbt build` (it reads
analytics.ml_fight_features) and before mma-scrape's /sync picks it up.

Writes to the analytics dataset:
- fight_predictions (replaced each run): red corner's win probability for
  every upcoming fight ("upcoming", from the model trained on everything),
  and for fights since the backtest cutoff ("backtest", from a model trained
  only on earlier fights, so it never saw them).
- fight_predictions_log (appended): each run's upcoming predictions, a record
  of what the model said before each fight happened.
- model_metrics (appended): the backtest's accuracy, one row per run.

    python -m ml.predict
    python -m ml.predict --dry-run    # print the summary, write nothing
"""

import argparse
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from google.cloud import bigquery

from ml.features import build_model_frame, load_model_input
from ml.model import MODEL_VERSION, TRAIN_START, SymmetricLogistic, labeled_fights, score
from warehouse.client import new_bigquery_client
from warehouse.loader import PROJECT

PREDICTIONS_TABLE = f"{PROJECT}.analytics.fight_predictions"
PREDICTIONS_LOG_TABLE = f"{PROJECT}.analytics.fight_predictions_log"
METRICS_TABLE = f"{PROJECT}.analytics.model_metrics"

# The backtest holds out the last two calendar years plus this one (e.g.
# 2024-01-01 on for a run in 2026): enough fights (~1,500) for a stable
# accuracy number, and recent enough to reflect today's sport.
BACKTEST_YEARS = 2

PREDICTION_SCHEMA = [
    bigquery.SchemaField("fight_id", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("red_fighter_id", "STRING"),
    bigquery.SchemaField("blue_fighter_id", "STRING"),
    bigquery.SchemaField("red_win_prob", "FLOAT64", mode="REQUIRED"),
    bigquery.SchemaField("kind", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("model_version", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("predicted_at", "TIMESTAMP", mode="REQUIRED"),
]

METRICS_SCHEMA = [
    bigquery.SchemaField("run_at", "TIMESTAMP", mode="REQUIRED"),
    bigquery.SchemaField("model_version", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("train_start", "DATE"),
    bigquery.SchemaField("test_start", "DATE"),
    bigquery.SchemaField("test_end", "DATE"),
    bigquery.SchemaField("test_fights", "INT64"),
    bigquery.SchemaField("accuracy", "FLOAT64"),
    bigquery.SchemaField("log_loss", "FLOAT64"),
    bigquery.SchemaField("brier", "FLOAT64"),
    bigquery.SchemaField("baseline_red_accuracy", "FLOAT64"),
    bigquery.SchemaField("experienced_test_fights", "INT64"),
    bigquery.SchemaField("experienced_accuracy", "FLOAT64"),
    bigquery.SchemaField("final_train_fights", "INT64"),
    bigquery.SchemaField("upcoming_fights", "INT64"),
]


def backtest_cutoff(labeled: pd.DataFrame) -> pd.Timestamp:
    latest = labeled["event_date"].max()
    return pd.Timestamp(year=latest.year - BACKTEST_YEARS, month=1, day=1)


def prediction_rows(fights, probabilities, kind, predicted_at) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "fight_id": fights["fight_id"].to_numpy(),
            "red_fighter_id": fights["red_fighter_id"].to_numpy(),
            "blue_fighter_id": fights["blue_fighter_id"].to_numpy(),
            "red_win_prob": np.round(probabilities, 4),
            "kind": kind,
            "model_version": MODEL_VERSION,
            "predicted_at": predicted_at,
        }
    )


def run(frame: pd.DataFrame, now: datetime):
    """Returns (predictions, metrics) without touching BigQuery."""
    labeled = labeled_fights(frame)
    upcoming = frame[~frame["event_completed"]]

    # 1. Backtest: train on fights before the cutoff, score the ones after.
    cutoff = backtest_cutoff(labeled)
    train = labeled[labeled["event_date"] < cutoff]
    test = labeled[labeled["event_date"] >= cutoff]
    x_train, medians = build_model_frame(train)
    x_test, _ = build_model_frame(test, medians)
    y_test = test["red_won"].to_numpy()
    backtest_model = SymmetricLogistic().fit(x_train, train["red_won"].to_numpy())
    backtest_p = backtest_model.predict_proba(x_test)[:, 1]
    backtest_score = score(y_test, backtest_p)
    experienced = ((test["red_prior_fights"] >= 3) & (test["blue_prior_fights"] >= 3)).to_numpy()

    # 2. Final model: every labeled fight, used for the upcoming ones.
    x_all, all_medians = build_model_frame(labeled)
    final_model = SymmetricLogistic().fit(x_all, labeled["red_won"].to_numpy())
    if len(upcoming):
        x_upcoming, _ = build_model_frame(upcoming, all_medians)
        upcoming_p = final_model.predict_proba(x_upcoming)[:, 1]
    else:
        upcoming_p = np.array([])

    predictions = pd.concat(
        [
            prediction_rows(upcoming, upcoming_p, "upcoming", now),
            prediction_rows(test, backtest_p, "backtest", now),
        ],
        ignore_index=True,
    )
    metrics = {
        "run_at": now,
        "model_version": MODEL_VERSION,
        "train_start": pd.Timestamp(TRAIN_START).date(),
        "test_start": cutoff.date(),
        "test_end": test["event_date"].max().date(),
        "test_fights": len(test),
        "accuracy": round(backtest_score["accuracy"], 4),
        "log_loss": round(backtest_score["log_loss"], 4),
        "brier": round(backtest_score["brier"], 4),
        "baseline_red_accuracy": round(float(y_test.mean()), 4),
        "experienced_test_fights": int(experienced.sum()),
        "experienced_accuracy": round(
            score(y_test[experienced], backtest_p[experienced])["accuracy"], 4
        ),
        "final_train_fights": len(labeled),
        "upcoming_fights": len(upcoming),
    }
    return predictions, metrics


def write(client, predictions: pd.DataFrame, metrics: dict) -> None:
    def load(rows, table, schema, disposition):
        job_config = bigquery.LoadJobConfig(schema=schema, write_disposition=disposition)
        client.load_table_from_dataframe(rows, table, job_config=job_config).result()

    load(predictions, PREDICTIONS_TABLE, PREDICTION_SCHEMA, bigquery.WriteDisposition.WRITE_TRUNCATE)
    upcoming = predictions[predictions["kind"] == "upcoming"]
    if len(upcoming):
        load(upcoming, PREDICTIONS_LOG_TABLE, PREDICTION_SCHEMA, bigquery.WriteDisposition.WRITE_APPEND)
    load(pd.DataFrame([metrics]), METRICS_TABLE, METRICS_SCHEMA, bigquery.WriteDisposition.WRITE_APPEND)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="print the summary, write nothing")
    args = parser.parse_args()

    now = datetime.now(timezone.utc)
    with new_bigquery_client(project=PROJECT) as client:
        frame = load_model_input(client)
        predictions, metrics = run(frame, now)

        print(
            f"Backtest {metrics['test_start']} to {metrics['test_end']}: "
            f"{metrics['accuracy']:.1%} accurate on {metrics['test_fights']} fights "
            f"(red corner won {metrics['baseline_red_accuracy']:.1%}; "
            f"{metrics['experienced_accuracy']:.1%} when both had 3+ UFC fights)"
        )
        print(
            f"Final model trained on {metrics['final_train_fights']} fights; "
            f"scored {metrics['upcoming_fights']} upcoming"
        )

        if args.dry_run:
            print("Dry run: nothing written")
            return

        write(client, predictions, metrics)
        print(f"Wrote {len(predictions)} predictions to {PREDICTIONS_TABLE}")


if __name__ == "__main__":
    main()
