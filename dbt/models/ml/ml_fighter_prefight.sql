-- One row per fighter per fight (completed and upcoming): who they fought and
-- their UFC record and per-minute stats from strictly earlier fights only.
-- Built from per-fight rows, not dim_fighters' career stats, which are as of
-- today and would leak each fight's own result into its features.

with flagged as (
    select * from {{ ref('ml_fighter_fights') }}
)

select
    fight_id,
    corner,
    fighter_id,
    opponent_id,
    event_date,
    event_completed,
    result,

    -- Record before this fight
    coalesce(sum(fought) over earlier, 0) as prior_fights,
    coalesce(sum(won) over earlier, 0) as prior_wins,
    coalesce(sum(lost) over earlier, 0) as prior_losses,
    coalesce(sum(won_by_finish) over earlier, 0) as prior_finish_wins,
    coalesce(sum(lost_by_finish) over earlier, 0) as prior_finish_losses,
    coalesce(sum(lost_by_ko) over earlier, 0) as prior_ko_losses,
    coalesce(sum(won) over last_3, 0) as wins_last_3,
    coalesce(sum(fought) over last_3, 0) as fights_last_3,
    date_diff(event_date, max(fought_on) over earlier, day) as days_since_last_fight,

    -- Rates over earlier fights with stats (null until there's at least one)
    sum(stat_seconds) over earlier / 60 as prior_stat_minutes,
    safe_divide(sum(if(stat_seconds > 0, sig_str_landed, 0)) over earlier,
        sum(stat_seconds) over earlier / 60) as sig_str_landed_per_min,
    safe_divide(sum(if(stat_seconds > 0, sig_str_absorbed, 0)) over earlier,
        sum(stat_seconds) over earlier / 60) as sig_str_absorbed_per_min,
    safe_divide(sum(if(stat_seconds > 0, sig_str_landed, 0)) over earlier,
        sum(if(stat_seconds > 0, sig_str_attempted, 0)) over earlier) as sig_str_accuracy,
    1 - safe_divide(sum(if(stat_seconds > 0, sig_str_absorbed, 0)) over earlier,
        sum(if(stat_seconds > 0, opp_sig_str_attempted, 0)) over earlier) as sig_str_defense,
    safe_divide(sum(if(stat_seconds > 0, td_landed, 0)) over earlier,
        sum(stat_seconds) over earlier / 900) as td_landed_per_15,
    safe_divide(sum(if(stat_seconds > 0, td_landed, 0)) over earlier,
        sum(if(stat_seconds > 0, td_attempted, 0)) over earlier) as td_accuracy,
    1 - safe_divide(sum(if(stat_seconds > 0, opp_td_landed, 0)) over earlier,
        sum(if(stat_seconds > 0, opp_td_attempted, 0)) over earlier) as td_defense,
    safe_divide(sum(if(stat_seconds > 0, sub_attempts, 0)) over earlier,
        sum(stat_seconds) over earlier / 900) as sub_attempts_per_15,
    safe_divide(sum(if(stat_seconds > 0, knockdowns, 0)) over earlier,
        sum(stat_seconds) over earlier / 900) as knockdowns_per_15,
    safe_divide(sum(if(stat_seconds > 0, knockdowns_absorbed, 0)) over earlier,
        sum(stat_seconds) over earlier / 900) as knockdowns_absorbed_per_15,
    safe_divide(sum(if(stat_seconds > 0, control_seconds, 0)) over earlier,
        sum(stat_seconds) over earlier) as control_share

from flagged
window
    -- Fighters don't fight twice on one date, so date order is fight order.
    earlier as (
        partition by fighter_id order by event_date, fight_id
        rows between unbounded preceding and 1 preceding
    ),
    last_3 as (
        partition by fighter_id order by event_date, fight_id
        rows between 3 preceding and 1 preceding
    )
