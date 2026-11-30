"""Compare the fight-outcome model with baselines and alternatives: train on
fights before a cutoff, score the fights after it. For choosing and tuning
the model; the nightly run (ml.predict) only fits the chosen one.

    python -m ml.backtest                  # train 2001-2023, test 2024 on
    python -m ml.backtest --cutoff 2023-01-01
"""

import argparse

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.features import build_model_frame, load_model_input
from ml.model import SymmetricLogistic, labeled_fights, score
from warehouse.client import new_bigquery_client
from warehouse.loader import PROJECT


def calibration_table(y, p) -> pd.DataFrame:
    """Folded to the favorite's side: "model said 60-65% → favorite won x%"."""
    fav_p = np.maximum(p, 1 - p)
    fav_won = np.where(p >= 0.5, y, 1 - y)
    edges = [0.5, 0.55, 0.6, 0.65, 0.7, 1.0]
    rows = []
    for low, high in zip(edges, edges[1:]):
        mask = (fav_p >= low) & (fav_p < high)
        if mask.sum():
            rows.append(
                {
                    "favorite_prob": f"{low:.0%}-{high:.0%}",
                    "fights": int(mask.sum()),
                    "avg_predicted": round(float(fav_p[mask].mean()), 3),
                    "favorite_won": round(float(fav_won[mask].mean()), 3),
                }
            )
    return pd.DataFrame(rows)


def describe(name, rows, y):
    first, last = rows["event_date"].min(), rows["event_date"].max()
    print(f"{name} {len(rows)} fights ({first:%Y-%m-%d} to {last:%Y-%m-%d}), red won {y.mean():.1%}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cutoff", default="2024-01-01")
    args = parser.parse_args()

    with new_bigquery_client(project=PROJECT) as client:
        frame = load_model_input(client)

    labeled = labeled_fights(frame)
    train = labeled[labeled["event_date"] < args.cutoff]
    test = labeled[labeled["event_date"] >= args.cutoff]

    x_train, medians = build_model_frame(train)
    x_test, _ = build_model_frame(test, medians)
    y_train, y_test = train["red_won"].to_numpy(), test["red_won"].to_numpy()
    describe("Train", train, y_train)
    describe("Test ", test, y_test)
    print()

    elo_p = 1 / (1 + 10 ** ((test["blue_elo"] - test["red_elo"]) / 400))
    results = {
        "Baseline: always red": score(y_test, np.full(len(y_test), y_train.mean())),
        "Baseline: higher Elo": score(y_test, elo_p.to_numpy()),
    }

    models = {
        "Logistic (with red-corner bias)": make_pipeline(
            StandardScaler(), LogisticRegression(C=0.1, max_iter=2000)
        ),
        "Logistic (corner-neutral)": SymmetricLogistic(),
        "Gradient boosting": HistGradientBoostingClassifier(
            max_iter=200, learning_rate=0.05, max_depth=3, l2_regularization=1.0, random_state=0
        ),
    }
    predictions = {}
    for name, model in models.items():
        model.fit(x_train, y_train)
        predictions[name] = model.predict_proba(x_test)[:, 1]
        results[name] = score(y_test, predictions[name])

    print(pd.DataFrame(results).T.round(4).to_string(), "\n")

    experienced = ((test["red_prior_fights"] >= 3) & (test["blue_prior_fights"] >= 3)).to_numpy()
    print(f"Both fighters with 3+ UFC fights ({experienced.sum()} test fights):")
    print(
        pd.DataFrame(
            {name: score(y_test[experienced], p[experienced]) for name, p in predictions.items()}
        ).T.round(4).to_string(),
        "\n",
    )

    best = min(predictions, key=lambda name: results[name]["log_loss"])
    print(f"Calibration, {best}:")
    print(calibration_table(y_test, predictions[best]).to_string(index=False), "\n")

    coefs = models["Logistic (corner-neutral)"].coefficients(x_train.columns)
    print("Corner-neutral logistic: strongest features (standardized coefficients)")
    print(coefs.reindex(coefs.abs().sort_values(ascending=False).index).head(10).round(3).to_string())


if __name__ == "__main__":
    main()
