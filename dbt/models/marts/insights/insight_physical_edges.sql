-- How often the fighter with a physical edge wins, by the size of the edge:
-- the longer reach (by inches) and the younger fighter (by years). Fights
-- since 2001 with a winner where both fighters' reach or birth date is known
-- and differs.
with fights as (
    select
        f.fighter_1_id,
        f.fighter_2_id,
        f.winner_fighter_id,
        red.reach_inches as red_reach,
        blue.reach_inches as blue_reach,
        red.date_of_birth as red_birth,
        blue.date_of_birth as blue_birth
    from {{ ref('fct_fights') }} as f
    inner join {{ ref('dim_fighters') }} as red on red.fighter_id = f.fighter_1_id
    inner join {{ ref('dim_fighters') }} as blue on blue.fighter_id = f.fighter_2_id
    where f.event_status = 'completed'
        and f.winner_fighter_id is not null
        and f.event_date >= '2001-01-01'
),

edges as (
    select
        'reach' as edge,
        abs(red_reach - blue_reach) as gap,
        if(red_reach > blue_reach, fighter_1_id, fighter_2_id) = winner_fighter_id as edge_won
    from fights
    where red_reach is not null and blue_reach is not null and red_reach != blue_reach

    union all

    select
        'age' as edge,
        abs(date_diff(red_birth, blue_birth, day)) / 365.25 as gap,
        -- The later birth date is the younger fighter.
        if(red_birth > blue_birth, fighter_1_id, fighter_2_id) = winner_fighter_id as edge_won
    from fights
    where red_birth is not null and blue_birth is not null and red_birth != blue_birth
),

bucketed as (
    select
        edge,
        edge_won,
        case
            when edge = 'reach' and gap <= 2 then 1
            when edge = 'reach' and gap <= 4 then 2
            when edge = 'reach' then 3
            when gap < 3 then 1
            when gap < 6 then 2
            when gap < 9 then 3
            else 4
        end as bucket_order
    from edges
)

select
    concat(edge, '-', bucket_order) as insight_row_id,
    edge,
    bucket_order,
    case concat(edge, '-', bucket_order)
        when 'reach-1' then '1–2 in'
        when 'reach-2' then '3–4 in'
        when 'reach-3' then '5+ in'
        when 'age-1' then 'Under 3 yrs'
        when 'age-2' then '3–6 yrs'
        when 'age-3' then '6–9 yrs'
        when 'age-4' then '9+ yrs'
    end as bucket,
    count(*) as fights,
    round(100 * countif(edge_won) / count(*), 1) as edge_win_pct
from bucketed
group by edge, bucket_order
