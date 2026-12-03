-- Does landing more significant strikes win? Two views, since 2001:
--   method: how often the fighter who out-landed their opponent won, by how
--           the fight ended (ties in strikes left out);
--   rounds: in three-round decisions, how often the fighter who out-landed
--           their opponent in 2 or all 3 rounds won (fights with a tied round
--           are left out, so every round has a winner).
with fights as (
    select
        fight_id,
        method_category,
        fighter_1_id,
        fighter_2_id,
        winner_fighter_id,
        fighter_1_sig_str_landed,
        fighter_2_sig_str_landed,
        array_length(round_lengths_seconds) as scheduled_rounds,
        finish_round
    from {{ ref('fct_fights') }}
    where event_status = 'completed'
        and winner_fighter_id is not null
        and event_date >= '2001-01-01'
        and method_category in ('KO/TKO', 'SUB', 'DEC')
),

by_method as (
    select
        method_category,
        if(fighter_1_sig_str_landed > fighter_2_sig_str_landed, fighter_1_id, fighter_2_id)
            = winner_fighter_id as volume_won
    from fights
    where fighter_1_sig_str_landed is not null
        and fighter_1_sig_str_landed != fighter_2_sig_str_landed
),

rounds as (
    select
        fight_id,
        round,
        max(if(corner = 1, sig_str_landed, null)) as red_landed,
        max(if(corner = 2, sig_str_landed, null)) as blue_landed
    from {{ ref('fct_fight_rounds') }}
    group by fight_id, round
),

three_round_decisions as (
    select
        f.fight_id,
        any_value(f.fighter_1_id) as fighter_1_id,
        any_value(f.winner_fighter_id) as winner_fighter_id,
        countif(r.red_landed > r.blue_landed) as red_rounds,
        countif(r.blue_landed > r.red_landed) as blue_rounds
    from fights as f
    inner join rounds as r on r.fight_id = f.fight_id
    where f.method_category = 'DEC' and f.scheduled_rounds = 3 and f.finish_round = 3
    group by f.fight_id
    having countif(r.red_landed = r.blue_landed) = 0 and count(*) = 3
),

by_rounds as (
    select
        greatest(red_rounds, blue_rounds) as rounds_won,
        (red_rounds > blue_rounds) = (winner_fighter_id = fighter_1_id) as volume_won
    from three_round_decisions
)

select
    concat('method-', method_category) as insight_row_id,
    'method' as chart,
    case method_category when 'KO/TKO' then 1 when 'DEC' then 2 else 3 end as sort_order,
    case method_category when 'KO/TKO' then 'KO/TKO' when 'DEC' then 'Decision' else 'Submission' end as label,
    count(*) as fights,
    round(100 * countif(volume_won) / count(*), 1) as volume_win_pct
from by_method
group by method_category

union all

select
    concat('rounds-', rounds_won) as insight_row_id,
    'rounds' as chart,
    rounds_won as sort_order,
    concat('Out-landed in ', rounds_won, ' of 3 rounds') as label,
    count(*) as fights,
    round(100 * countif(volume_won) / count(*), 1) as volume_win_pct
from by_rounds
group by rounds_won
