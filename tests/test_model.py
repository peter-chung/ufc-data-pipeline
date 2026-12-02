"""The fight-outcome model's guarantees and helpers."""

import numpy as np
import pandas as pd
import pytest

from ml.model import TRAIN_START, SymmetricLogistic, flip, labeled_fights, score


def random_features(n=400, seed=0):
    rng = np.random.default_rng(seed)
    X = pd.DataFrame({"diff_elo": rng.normal(0, 100, n), "diff_reach": rng.normal(0, 3, n)})
    X["red_debut"] = (rng.random(n) < 0.1).astype(float)
    X["blue_debut"] = (rng.random(n) < 0.1).astype(float)
    # The higher-rated fighter usually wins.
    y = (X["diff_elo"] + rng.normal(0, 80, n) > 0).astype(int).to_numpy()
    return X, y


def test_flip_negates_differences_and_swaps_debut_flags():
    X = pd.DataFrame({"diff_elo": [50.0], "red_debut": [1.0], "blue_debut": [0.0]})

    flipped = flip(X)

    assert flipped.loc[0, "diff_elo"] == -50.0
    assert (flipped.loc[0, "red_debut"], flipped.loc[0, "blue_debut"]) == (0.0, 1.0)


def test_swapping_corners_gives_exactly_one_minus_p():
    X, y = random_features()
    model = SymmetricLogistic().fit(X, y)

    p = model.predict_proba(X)[:, 1]
    p_swapped = model.predict_proba(flip(X))[:, 1]

    np.testing.assert_allclose(p + p_swapped, 1.0, atol=1e-12)


def test_the_model_learns_the_obvious_signal():
    X, y = random_features()
    model = SymmetricLogistic().fit(X, y)

    assert model.coefficients(X.columns)["diff_elo"] > 0
    assert score(y, model.predict_proba(X)[:, 1])["accuracy"] > 0.7


def test_labeled_fights_keeps_completed_decided_fights_from_train_start():
    frame = pd.DataFrame(
        {
            "event_completed": [True, True, False, True],
            "red_won": [1.0, np.nan, np.nan, 0.0],
            "event_date": [TRAIN_START, "2020-05-01", "2027-01-01", "1999-01-01"],
        }
    )

    labeled = labeled_fights(frame)

    assert labeled.index.tolist() == [0]
    assert labeled["red_won"].dtype.kind == "i"


def test_score_on_perfect_and_coin_flip_predictions():
    y = np.array([1, 0, 1, 0])

    perfect = score(y, np.array([1.0, 0.0, 1.0, 0.0]))
    assert perfect["accuracy"] == 1.0
    assert perfect["brier"] == pytest.approx(0.0, abs=1e-9)

    coin_flip = score(y, np.full(4, 0.5))
    assert coin_flip["brier"] == pytest.approx(0.25)
    assert coin_flip["log_loss"] == pytest.approx(np.log(2))
