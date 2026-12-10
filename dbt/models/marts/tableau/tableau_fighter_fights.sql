-- One row per fighter per completed UFC fight since 2001: the "long" shape
-- Tableau works best with for per-fighter analysis (career totals, win
-- rates, styles). Written to the Tableau Google Sheet with tableau_fights.
with fights as (
    select * from {{ ref('fct_fights') }}
    where event_status = 'completed' and event_date >= '2001-01-01'
),

corners as (
    select
        f.*,
        corner.corner,
        corner.fighter_id,
        corner.opponent_id,
        corner.result,
        corner.knockdowns,
        corner.sig_landed,
        corner.sig_attempted,
        corner.sig_absorbed,
        corner.td_landed,
        corner.td_attempted,
        corner.control_seconds
    from fights as f
    cross join unnest([
        struct(
            'Red' as corner, f.fighter_1_id as fighter_id, f.fighter_2_id as opponent_id,
            f.fighter_1_result as result, f.fighter_1_knockdowns as knockdowns,
            f.fighter_1_sig_str_landed as sig_landed, f.fighter_1_sig_str_attempted as sig_attempted,
            f.fighter_2_sig_str_landed as sig_absorbed, f.fighter_1_td_landed as td_landed,
            f.fighter_1_td_attempted as td_attempted, f.fighter_1_control_time_seconds as control_seconds
        ),
        struct(
            'Blue', f.fighter_2_id, f.fighter_1_id,
            f.fighter_2_result, f.fighter_2_knockdowns,
            f.fighter_2_sig_str_landed, f.fighter_2_sig_str_attempted,
            f.fighter_1_sig_str_landed, f.fighter_2_td_landed,
            f.fighter_2_td_attempted, f.fighter_2_control_time_seconds
        )
    ]) as corner
)

select
    concat(c.fight_id, '-', c.fighter_id) as fighter_fight_id,
    c.fight_id,
    c.fighter_id,
    concat(me.first_name, ' ', me.last_name) as fighter,
    concat(opp.first_name, ' ', opp.last_name) as opponent,
    c.event_name,
    c.event_date,
    extract(year from c.event_date) as year,
    c.event_country as country,
    c.weight_class,
    if(starts_with(c.weight_class, 'Women'), 'Women', 'Men') as division,
    c.corner,
    case c.result
        when 'W' then 'Win'
        when 'L' then 'Loss'
        when 'D' then 'Draw'
        when 'NC' then 'No Contest'
        else 'Unknown'
    end as result,
    case c.method_category
        when 'KO/TKO' then 'KO/TKO'
        when 'SUB' then 'Submission'
        when 'DEC' then 'Decision'
        when 'DQ' then 'Disqualification'
        else 'Other'
    end as method,
    c.finish_round,
    round(c.fight_duration_seconds / 60, 2) as fight_minutes,
    c.knockdowns,
    c.sig_landed as sig_strikes_landed,
    c.sig_attempted as sig_strikes_attempted,
    c.sig_absorbed as sig_strikes_absorbed,
    c.td_landed as takedowns_landed,
    c.td_attempted as takedowns_attempted,
    round(c.control_seconds / 60, 2) as control_minutes,
    -- Profile values are current, except age, which is at the fight date.
    date_diff(c.event_date, me.date_of_birth, day) / 365.25 as age_at_fight,
    me.reach_inches,
    me.height_inches,
    me.stance
from corners as c
left join {{ ref('dim_fighters') }} as me on me.fighter_id = c.fighter_id
left join {{ ref('dim_fighters') }} as opp on opp.fighter_id = c.opponent_id
