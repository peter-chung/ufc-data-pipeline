"""The fight-outcome model and how it's scored (shared by backtest and the
nightly predictions)."""

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# v2 (Nov 2026): added pro win rate and recency-weighted rates.
MODEL_VERSION = "logreg-corner-neutral-v2"

# Before 2001 ufcstats has few per-fight stats and the sport (no weight
# classes, tournaments) looks little like today's.
TRAIN_START = "2001-01-01"


def flip(X: pd.DataFrame) -> pd.DataFrame:
    """The same fights seen from the other corner."""
    flipped = -X
    flipped["red_debut"], flipped["blue_debut"] = X["blue_debut"], X["red_debut"]
    return flipped


class SymmetricLogistic:
    """Logistic regression that ignores which corner a fighter is in: trained
    on every fight from both sides, no intercept, and scored as the average of
    both views, so swapping the corners gives exactly 1 - p.

    Red-corner placement says something (the favorite or champion usually
    gets red), but how much has changed a lot: red won 64% of 2001-2023 fights
    and 55% since. Leaving it out predicted recent fights better."""

    def __init__(self, C=0.1):
        self.model = make_pipeline(
            StandardScaler(with_mean=False),
            LogisticRegression(C=C, fit_intercept=False, max_iter=2000),
        )

    def fit(self, X, y):
        self.model.fit(pd.concat([X, flip(X)]), np.concatenate([y, 1 - y]))
        return self

    def predict_proba(self, X):
        red = self.model.predict_proba(X)[:, 1]
        red_from_blue_side = 1 - self.model.predict_proba(flip(X))[:, 1]
        p = (red + red_from_blue_side) / 2
        return np.column_stack([1 - p, p])

    def coefficients(self, columns) -> pd.Series:
        return pd.Series(self.model[-1].coef_[0], index=columns)


def labeled_fights(frame: pd.DataFrame) -> pd.DataFrame:
    """Completed fights with a winner (no draws or no contests), from TRAIN_START."""
    labeled = frame[
        frame["event_completed"]
        & frame["red_won"].notna()
        & (frame["event_date"] >= TRAIN_START)
    ].copy()
    labeled["red_won"] = labeled["red_won"].astype(int)
    return labeled


def score(y, p) -> dict:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return {
        "accuracy": float(accuracy_score(y, p >= 0.5)),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
    }
