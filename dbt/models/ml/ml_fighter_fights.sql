-- One row per fighter per fight (completed and upcoming), from that fighter's
-- side: this fight's own numbers, and flags that only count completed fights
-- (and, for rates, only fights ufcstats has stats for), so upcoming bouts add
-- nothing to totals. ml_fighter_prefight sums earlier rows of this; ml/ also
-- reads it to weight recent fights more.

with fights as (
    select *
    from {{ ref('fct_fights') }}
    where event_status in ('completed', 'upcoming')
),

-- Each fight twice, once from each corner's point of view.
sides as (
    select
        fight_id,
        event_date,
        fight_order,
        event_completed,
        method_category,
        fight_duration_seconds,
        1 as corner,
        fighter_1_id as fighter_id,
        fighter_2_id as opponent_id,
        fighter_1_result as result,
        fighter_1_knockdowns as knockdowns,
        fighter_2_knockdowns as knockdowns_absorbed,
        fighter_1_sig_str_landed as sig_str_landed,
        fighter_1_sig_str_attempted as sig_str_attempted,
        fighter_2_sig_str_landed as sig_str_absorbed,
        fighter_2_sig_str_attempted as opp_sig_str_attempted,
        fighter_1_td_landed as td_landed,
        fighter_1_td_attempted as td_attempted,
        fighter_2_td_landed as opp_td_landed,
        fighter_2_td_attempted as opp_td_attempted,
        fighter_1_sub_attempts as sub_attempts,
        fighter_1_control_time_seconds as control_seconds
    from fights

    union all

    select
        fight_id,
        event_date,
        fight_order,
        event_completed,
        method_category,
        fight_duration_seconds,
        2 as corner,
        fighter_2_id,
        fighter_1_id,
        fighter_2_result,
        fighter_2_knockdowns,
        fighter_1_knockdowns,
        fighter_2_sig_str_landed,
        fighter_2_sig_str_attempted,
        fighter_1_sig_str_landed,
        fighter_1_sig_str_attempted,
        fighter_2_td_landed,
        fighter_2_td_attempted,
        fighter_1_td_landed,
        fighter_1_td_attempted,
        fighter_2_sub_attempts,
        fighter_2_control_time_seconds
    from fights
),

flagged as (
    select
        *,
        if(event_completed, 1, 0) as fought,
        if(event_completed and result = 'W', 1, 0) as won,
        if(event_completed and result = 'L', 1, 0) as lost,
        if(event_completed and result = 'W' and method_category in ('KO/TKO', 'SUB'), 1, 0)
            as won_by_finish,
        if(event_completed and result = 'L' and method_category in ('KO/TKO', 'SUB'), 1, 0)
            as lost_by_finish,
        if(event_completed and result = 'L' and method_category = 'KO/TKO', 1, 0) as lost_by_ko,
        if(event_completed and sig_str_attempted is not null, fight_duration_seconds, 0)
            as stat_seconds,
        if(event_completed, event_date, null) as fought_on
    from sides
    where fighter_id is not null
)

select * from flagged
