-- One row per fight: the red corner's (fighter_1) and blue corner's
-- (fighter_2) pre-fight features side by side, plus physical attributes as of
-- fight night, and the label red_won (null for draws, no contests and
-- upcoming fights). Training and scoring both read this.

with prefight as (
    select * from {{ ref('ml_fighter_prefight') }}
),

fighters as (
    select
        fighter_id, height_inches, reach_inches, stance, date_of_birth,
        -- ufcstats profiles show the whole pro record, as of today; what isn't
        -- UFC is treated as before the UFC (see _ml.yml for the caveat).
        greatest(career_wins - wins, 0) as pre_ufc_wins,
        greatest(career_losses - losses, 0) as pre_ufc_losses
    from {{ ref('dim_fighters') }}
),

corner as (
    select
        p.*,
        f.height_inches,
        f.reach_inches,
        f.stance,
        f.pre_ufc_wins,
        f.pre_ufc_losses,
        date_diff(p.event_date, f.date_of_birth, day) / 365.25 as age_years
    from prefight as p
    left join fighters as f using (fighter_id)
)

select
    fights.fight_id,
    fights.event_id,
    fights.event_date,
    fights.event_completed,
    fights.weight_class,
    fights.fight_order,
    fights.fighter_1_id as red_fighter_id,
    fights.fighter_2_id as blue_fighter_id,
    case
        when fights.fighter_1_result = 'W' then 1
        when fights.fighter_2_result = 'W' then 0
    end as red_won,

    {% set feature_columns = [
        'prior_fights', 'prior_wins', 'prior_losses', 'prior_finish_wins',
        'prior_finish_losses', 'prior_ko_losses', 'wins_last_3', 'fights_last_3',
        'days_since_last_fight', 'prior_stat_minutes', 'sig_str_landed_per_min',
        'sig_str_absorbed_per_min', 'sig_str_accuracy', 'sig_str_defense',
        'td_landed_per_15', 'td_accuracy', 'td_defense', 'sub_attempts_per_15',
        'knockdowns_per_15', 'knockdowns_absorbed_per_15', 'control_share',
        'height_inches', 'reach_inches', 'stance', 'age_years',
        'pre_ufc_wins', 'pre_ufc_losses',
    ] %}
    {% for column in feature_columns %}
    red.{{ column }} as red_{{ column }},
    blue.{{ column }} as blue_{{ column }},
    {% endfor %}

from {{ ref('fct_fights') }} as fights
inner join corner as red
    on red.fight_id = fights.fight_id and red.corner = 1
inner join corner as blue
    on blue.fight_id = fights.fight_id and blue.corner = 2
where fights.event_status in ('completed', 'upcoming')
