-- One row per completed UFC fight since 2001, flat and labelled for Tableau
-- (ufc-data-pipeline/tableau/update_sheet.py writes it to the Google Sheet
-- Tableau Public reads; columns become "Title Case" headers there).
with fights as (
    select
        *,
        concat(fighter_1_first_name, ' ', fighter_1_last_name) as red_name,
        concat(fighter_2_first_name, ' ', fighter_2_last_name) as blue_name
    from {{ ref('fct_fights') }}
    where event_status = 'completed' and event_date >= '2001-01-01'
),

-- The model's prediction for each fight, from the same corners: the last
-- logged prediction made before fight day was over (runs are at 12:00 UTC),
-- else the backtest prediction (a model trained only on earlier fights).
pre_fight as (
    select l.fight_id, l.red_win_prob, 'Pre-fight' as prediction_type
    from {{ source('ml', 'fight_predictions_log') }} as l
    inner join fights as f
        on f.fight_id = l.fight_id
        and f.fighter_1_id = l.red_fighter_id
        and f.fighter_2_id = l.blue_fighter_id
        and l.predicted_at < timestamp(date_add(f.event_date, interval 1 day))
    qualify row_number() over (partition by l.fight_id order by l.predicted_at desc) = 1
),

backtest as (
    select p.fight_id, p.red_win_prob, 'Backtest' as prediction_type
    from {{ source('ml', 'fight_predictions') }} as p
    inner join fights as f
        on f.fight_id = p.fight_id
        and f.fighter_1_id = p.red_fighter_id
        and f.fighter_2_id = p.blue_fighter_id
    where p.kind = 'backtest'
),

predictions as (
    select * from pre_fight
    union all
    select * from backtest
    where fight_id not in (select fight_id from pre_fight)
)

select
    f.fight_id,
    f.event_name,
    f.event_date,
    extract(year from f.event_date) as year,
    f.event_city as city,
    f.event_state as state,
    f.event_country as country,
    c.latitude,
    c.longitude,
    f.weight_class,
    if(starts_with(f.weight_class, 'Women'), 'Women', 'Men') as division,
    f.fight_order = 0 as main_event,
    f.red_name as red_corner,
    f.blue_name as blue_corner,
    case
        when f.fighter_1_result = 'W' then f.red_name
        when f.fighter_2_result = 'W' then f.blue_name
    end as winner,
    case
        when f.winner_fighter_id is not null then 'Winner'
        when f.fighter_1_result = 'D' then 'Draw'
        when f.fighter_1_result = 'NC' then 'No Contest'
        else 'Unknown'
    end as outcome,
    case f.method_category
        when 'KO/TKO' then 'KO/TKO'
        when 'SUB' then 'Submission'
        when 'DEC' then 'Decision'
        when 'DQ' then 'Disqualification'
        else 'Other'
    end as method,
    f.method as method_detail,
    f.finish_round,
    round(f.fight_duration_seconds / 60, 2) as fight_minutes,
    array_length(f.round_lengths_seconds) as scheduled_rounds,
    f.fighter_1_knockdowns as red_knockdowns,
    f.fighter_2_knockdowns as blue_knockdowns,
    f.fighter_1_sig_str_landed as red_sig_strikes_landed,
    f.fighter_1_sig_str_attempted as red_sig_strikes_attempted,
    f.fighter_2_sig_str_landed as blue_sig_strikes_landed,
    f.fighter_2_sig_str_attempted as blue_sig_strikes_attempted,
    f.fighter_1_td_landed as red_takedowns,
    f.fighter_2_td_landed as blue_takedowns,
    round(f.fighter_1_control_time_seconds / 60, 2) as red_control_minutes,
    round(f.fighter_2_control_time_seconds / 60, 2) as blue_control_minutes,
    p.prediction_type,
    round(p.red_win_prob, 4) as model_red_win_probability,
    case
        when p.red_win_prob is null then null
        when p.red_win_prob >= 0.5 then f.red_name
        else f.blue_name
    end as model_pick,
    case
        when p.red_win_prob is null or f.winner_fighter_id is null then null
        else (p.red_win_prob >= 0.5) = (f.fighter_1_result = 'W')
    end as model_correct
from fights as f
left join predictions as p on p.fight_id = f.fight_id
-- City-centre coordinates for Tableau's map (dbt/seeds/venue_city_coords.csv).
left join {{ ref('venue_city_coords') }} as c
    on c.country = f.event_country and c.city = f.event_city
