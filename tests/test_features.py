"""Model features computed in Python: Elo and recency-weighted rates."""

import math

import numpy as np
import pandas as pd
import pytest

from ml.features import ELO_K, ELO_START, WEIGHTED_HALF_LIFE, _WEIGHTED_AMOUNTS, add_elo, add_weighted_rates


def fights(*rows):
    """(fight_id, event_date, red, blue, completed, red_won) per fight, in date order."""
    return pd.DataFrame(
        rows,
        columns=["fight_id", "event_date", "red_fighter_id", "blue_fighter_id", "event_completed", "red_won"],
    )


class TestElo:
    def test_a_win_between_newcomers_moves_both_by_half_k(self):
        frame = add_elo(fights(("f1", "2020-01-01", "a", "b", True, 1.0), ("f2", "2021-01-01", "a", "b", True, 0.0)))

        # Each fight records the ratings going in, so f1 starts level.
        assert (frame.loc[0, "red_elo"], frame.loc[0, "blue_elo"]) == (ELO_START, ELO_START)
        assert frame.loc[1, "red_elo"] == ELO_START + ELO_K / 2
        assert frame.loc[1, "blue_elo"] == ELO_START - ELO_K / 2

    def test_draws_and_upcoming_fights_dont_move_ratings(self):
        frame = add_elo(
            fights(
                ("f1", "2020-01-01", "a", "b", True, np.nan),  # draw / no contest
                ("f2", "2021-01-01", "a", "b", False, np.nan),  # upcoming
                ("f3", "2022-01-01", "a", "b", False, np.nan),
            )
        )

        assert (frame["red_elo"] == ELO_START).all()
        assert (frame["blue_elo"] == ELO_START).all()

    def test_an_upset_moves_ratings_more_than_an_expected_win(self):
        frame = add_elo(
            fights(
                ("f1", "2020-01-01", "a", "b", True, 1.0),  # a is now the favorite
                ("f2", "2021-01-01", "a", "c", True, 1.0),  # a beats a newcomer: small gain
                ("f3", "2022-01-01", "b", "a", True, 1.0),  # b upsets a: big gain
                ("f4", "2023-01-01", "a", "b", False, np.nan),
            )
        )
        # Ratings are recorded going into each fight, so a fighter's gain from
        # one fight is their rating in the next row minus this one.
        a_gain_f2 = frame.loc[2, "blue_elo"] - frame.loc[1, "red_elo"]
        b_gain_f3 = frame.loc[3, "blue_elo"] - frame.loc[2, "red_elo"]

        assert 0 < a_gain_f2 < ELO_K / 2  # the favorite won: less than an even fight's gain
        assert b_gain_f3 > ELO_K / 2  # the underdog won: more than an even fight's gain


def fighter_fights(*rows):
    """(fighter_id, fight_id, event_date, sig_str_landed, stat_seconds); other amounts zero."""
    frame = pd.DataFrame(rows, columns=["fighter_id", "fight_id", "event_date", "sig_str_landed", "stat_seconds"])
    for column in _WEIGHTED_AMOUNTS:
        if column not in frame:
            frame[column] = 0
    return frame


class TestWeightedRates:
    frame = fights(
        ("f1", "2020-01-01", "a", "x", True, 1.0),
        ("f2", "2021-01-01", "a", "y", True, 1.0),
        ("f3", "2022-01-01", "a", "z", False, np.nan),
    )
    stats = fighter_fights(
        ("a", "f1", "2020-01-01", 10, 300),
        ("a", "f2", "2021-01-01", 30, 300),
    )

    def test_a_fight_never_sees_its_own_or_later_stats(self):
        rates = add_weighted_rates(self.frame, self.stats)["red_weighted_sig_str_landed_per_min"]

        assert math.isnan(rates[0])  # no fights with stats before f1
        assert rates[1] == pytest.approx(10 / 5)  # only f1 counts going into f2

    def test_earlier_fights_count_less(self):
        rates = add_weighted_rates(self.frame, self.stats)["red_weighted_sig_str_landed_per_min"]
        decay = 0.5 ** (1 / WEIGHTED_HALF_LIFE)

        expected = (10 * decay + 30) / ((300 * decay + 300) / 60)
        assert rates[2] == pytest.approx(expected)
        # Weighted toward the more recent, higher-volume fight.
        assert rates[2] > (10 + 30) / 10

    def test_fighters_without_stats_get_nan(self):
        rates = add_weighted_rates(self.frame, self.stats)["blue_weighted_sig_str_landed_per_min"]

        assert rates.isna().all()
