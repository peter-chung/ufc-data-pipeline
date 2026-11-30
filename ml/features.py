"""Pre-fight features for the fight-outcome model.

Reads analytics.ml_fight_features (one row per fight, each corner's record
and stats from strictly earlier fights; see dbt/models/ml) and turns it into
the model's input: red-minus-blue differences, plus two things computed here
in fight order: an Elo rating, and per-minute rates that weight a fighter's
recent fights more than old ones.
"""

import numpy as np
import pandas as pd

FEATURES_TABLE = "ufc-data-pipeline.analytics.ml_fight_features"
FIGHTER_FIGHTS_TABLE = "ufc-data-pipeline.analytics.ml_fighter_fights"

ELO_START = 1500.0
ELO_K = 40.0

# Recency-weighted rates: a fight counts half as much as the one this many
# fights after it. 2 beat 1, 3, 5 and 8 in the backtests (Nov 2026).
WEIGHTED_HALF_LIFE = 2

# Per-corner columns from ml_fight_features (without the red_/blue_ prefix)
# that go into the model as red-minus-blue differences.
RATE_COLUMNS = [
    "sig_str_landed_per_min",
    "sig_str_absorbed_per_min",
    "sig_str_accuracy",
    "sig_str_defense",
    "td_landed_per_15",
    "td_accuracy",
    "td_defense",
    "sub_attempts_per_15",
    "knockdowns_per_15",
    "knockdowns_absorbed_per_15",
    "control_share",
]
PHYSICAL_COLUMNS = ["height_inches", "reach_inches", "age_years"]


def load_fight_features(client) -> pd.DataFrame:
    query = f"SELECT * FROM `{FEATURES_TABLE}` ORDER BY event_date, fight_id"
    frame = client.query(query).to_dataframe(create_bqstorage_client=False)
    frame["event_date"] = pd.to_datetime(frame["event_date"])
    return frame


def load_fighter_fights(client) -> pd.DataFrame:
    """Each fighter's own numbers in every completed fight with stats."""
    query = f"""
        SELECT * FROM `{FIGHTER_FIGHTS_TABLE}`
        WHERE event_completed AND stat_seconds > 0
        ORDER BY event_date, fight_id
    """
    frame = client.query(query).to_dataframe(create_bqstorage_client=False)
    frame["event_date"] = pd.to_datetime(frame["event_date"])
    return frame


def load_model_input(client) -> pd.DataFrame:
    """ml_fight_features plus the features computed here (Elo, weighted rates)."""
    frame = add_elo(load_fight_features(client))
    return add_weighted_rates(frame, load_fighter_fights(client))


# Amounts summed for the recency-weighted rates, and how each rate is formed
# from the sums: (numerator, denominator, seconds per unit, one_minus).
_WEIGHTED_AMOUNTS = [
    "stat_seconds", "sig_str_landed", "sig_str_attempted", "sig_str_absorbed",
    "opp_sig_str_attempted", "td_landed", "td_attempted", "opp_td_landed",
    "opp_td_attempted", "sub_attempts", "knockdowns", "knockdowns_absorbed",
    "control_seconds",
]
_WEIGHTED_RATES = {
    "sig_str_landed_per_min": ("sig_str_landed", "stat_seconds", 60, False),
    "sig_str_absorbed_per_min": ("sig_str_absorbed", "stat_seconds", 60, False),
    "sig_str_accuracy": ("sig_str_landed", "sig_str_attempted", 1, False),
    "sig_str_defense": ("sig_str_absorbed", "opp_sig_str_attempted", 1, True),
    "td_landed_per_15": ("td_landed", "stat_seconds", 900, False),
    "td_accuracy": ("td_landed", "td_attempted", 1, False),
    "td_defense": ("opp_td_landed", "opp_td_attempted", 1, True),
    "sub_attempts_per_15": ("sub_attempts", "stat_seconds", 900, False),
    "knockdowns_per_15": ("knockdowns", "stat_seconds", 900, False),
    "knockdowns_absorbed_per_15": ("knockdowns_absorbed", "stat_seconds", 900, False),
    "control_share": ("control_seconds", "stat_seconds", 1, False),
}


def add_weighted_rates(
    frame: pd.DataFrame, fighter_fights: pd.DataFrame, half_life: float = WEIGHTED_HALF_LIFE
) -> pd.DataFrame:
    """Adds red_weighted_<rate> / blue_weighted_<rate>: the same per-minute rates
    as the career ones, but each earlier fight counts half as much as the
    one `half_life` fights after it, so they follow a fighter's current form.
    Only fights before this one count; null until a fighter has a fight with
    stats. Computed here rather than in SQL to make the half-life easy to tune.
    """
    decay = 0.5 ** (1 / half_life)
    amounts = fighter_fights[_WEIGHTED_AMOUNTS].astype("float64").fillna(0).to_numpy()
    sums: dict[str, np.ndarray] = {}
    before: dict[tuple[str, str], np.ndarray] = {}

    # Snapshot each fighter's sums going into each fight in `frame`, then
    # fold in their fights with stats, in date order.
    events = sorted(
        [(row.event_date, row.fight_id, 0, i) for i, row in enumerate(frame.itertuples(index=False))]
        + [(row.event_date, row.fight_id, 1, i) for i, row in enumerate(fighter_fights.itertuples(index=False))]
    )
    red_ids = frame["red_fighter_id"].to_numpy()
    blue_ids = frame["blue_fighter_id"].to_numpy()
    fight_ids = frame["fight_id"].to_numpy()
    ff_fighters = fighter_fights["fighter_id"].to_numpy()
    for _, _, is_stats_row, i in events:
        if is_stats_row:
            fighter = ff_fighters[i]
            sums[fighter] = sums.get(fighter, 0) * decay + amounts[i]
        else:
            for fighter in (red_ids[i], blue_ids[i]):
                if fighter in sums:
                    before[(fight_ids[i], fighter)] = sums[fighter]

    index = {name: k for k, name in enumerate(_WEIGHTED_AMOUNTS)}
    frame = frame.copy()
    for corner, ids in (("red", red_ids), ("blue", blue_ids)):
        missing = np.full(len(_WEIGHTED_AMOUNTS), np.nan)
        rows = np.array([before.get((f, x), missing) for f, x in zip(fight_ids, ids)])
        for name, (num, den, scale, one_minus) in _WEIGHTED_RATES.items():
            with np.errstate(divide="ignore", invalid="ignore"):
                denominator = rows[:, index[den]] / scale
                rate = rows[:, index[num]] / np.where(denominator > 0, denominator, np.nan)
            frame[f"{corner}_weighted_{name}"] = 1 - rate if one_minus else rate
    return frame


def add_elo(frame: pd.DataFrame) -> pd.DataFrame:
    """Adds red_elo / blue_elo: each fighter's Elo going into the fight.

    Walks fights in date order. Wins and losses move ratings; draws and no
    contests don't (too few to matter). Upcoming fights get the fighters'
    current ratings and don't change them.
    """
    ratings: dict[str, float] = {}
    red_elo, blue_elo = [], []

    for row in frame.itertuples(index=False):
        red = ratings.get(row.red_fighter_id, ELO_START)
        blue = ratings.get(row.blue_fighter_id, ELO_START)
        red_elo.append(red)
        blue_elo.append(blue)

        if row.event_completed and not pd.isna(row.red_won):
            expected_red = 1 / (1 + 10 ** ((blue - red) / 400))
            change = ELO_K * (float(row.red_won) - expected_red)
            ratings[row.red_fighter_id] = red + change
            ratings[row.blue_fighter_id] = blue - change

    frame = frame.copy()
    frame["red_elo"] = red_elo
    frame["blue_elo"] = blue_elo
    return frame


def _corner_features(frame: pd.DataFrame, corner: str) -> pd.DataFrame:
    """Derived per-corner features (debuts and missing values left as NaN)."""
    c = lambda name: frame[f"{corner}_{name}"].astype("float64")  # noqa: E731
    fights = c("prior_fights")

    out = pd.DataFrame(index=frame.index)
    out["elo"] = frame[f"{corner}_elo"]
    out["log_prior_fights"] = np.log1p(fights)
    # Smoothed toward .500 so a 1-0 fighter isn't "100%".
    out["win_rate"] = (c("prior_wins") + 1) / (fights + 2)
    out["finish_win_rate"] = c("prior_finish_wins") / fights.where(fights > 0)
    out["finish_loss_rate"] = c("prior_finish_losses") / fights.where(fights > 0)
    out["ko_losses"] = c("prior_ko_losses")
    out["recent_win_rate"] = c("wins_last_3") / c("fights_last_3").where(c("fights_last_3") > 0)
    out["log_days_off"] = np.log1p(c("days_since_last_fight"))
    out["southpaw"] = (frame[f"{corner}_stance"] == "Southpaw").astype(float)
    for name in RATE_COLUMNS + PHYSICAL_COLUMNS:
        out[name] = c(name)
    for name in RATE_COLUMNS:
        out[f"weighted_{name}"] = c(f"weighted_{name}")

    # Whole pro record before this fight: UFC so far plus everything outside
    # the UFC (as of today; see ml_fight_features), smoothed like win_rate.
    # Mostly tells debuts and newcomers apart (15-0 vs 5-4 coming in).
    pro_wins = c("pre_ufc_wins") + c("prior_wins")
    pro_losses = c("pre_ufc_losses") + c("prior_losses")
    out["pro_win_rate"] = (pro_wins + 1) / (pro_wins + pro_losses + 2)
    return out


def build_model_frame(frame: pd.DataFrame, medians: pd.Series | None = None):
    """Model inputs: red-minus-blue differences plus debut flags.

    Missing per-corner values (a debut has no stats yet; some profiles lack
    reach or birth date) are filled with medians, taken from the training
    rows when `medians` isn't given. Returns (X, medians).
    """
    red = _corner_features(frame, "red")
    blue = _corner_features(frame, "blue")

    if medians is None:
        medians = pd.concat([red, blue]).median()
    red = red.fillna(medians)
    blue = blue.fillna(medians)

    X = (red - blue).add_prefix("diff_")
    X["red_debut"] = (frame["red_prior_fights"] == 0).astype(float)
    X["blue_debut"] = (frame["blue_prior_fights"] == 0).astype(float)
    return X, medians
