-- One row per fighter per round, from the per-round stat rows ufcstats lists
-- under each fight. stg_events__fights keeps only the totals row (round null);
-- this model keeps the rest. Corner 1 is fighter_1 (red), corner 2 fighter_2.
{% set landed_of_attempted = [
    'sig_str', 'total_str', 'td',
    'head_str', 'body_str', 'leg_str',
    'distance_str', 'clinch_str', 'ground_str',
] %}

with source as (
    select * from {{ source('raw', 'ufcstats_events') }}
    qualify row_number() over (partition by id order by loaded_at desc) = 1
),

rounds as (
    select
        fight.id as fight_id,
        source.id as event_id,
        corner.corner,
        corner.fighter_id,
        stats
    from source
    cross join unnest(fights) as fight
    cross join unnest([
        struct(1 as corner, fight.fighter_1.id as fighter_id, fight.fighter_1_stats as round_stats),
        struct(2 as corner, fight.fighter_2.id as fighter_id, fight.fighter_2_stats as round_stats)
    ]) as corner
    cross join unnest(corner.round_stats) as stats
    where stats.round is not null
)

select
    concat(fight_id, '-', corner, '-', stats.round) as fight_round_id,
    fight_id,
    event_id,
    corner,
    fighter_id,
    stats.round,
    safe_cast(stats.knockdowns as int64) as knockdowns,
    {% for stat in landed_of_attempted %}
    safe_cast(regexp_extract(stats.{{ stat }}, r'^(\d+) of') as int64) as {{ stat }}_landed,
    safe_cast(regexp_extract(stats.{{ stat }}, r'of (\d+)$') as int64) as {{ stat }}_attempted,
    {% endfor %}
    safe_cast(stats.sub_attempts as int64) as sub_attempts,
    safe_cast(stats.reversals as int64) as reversals,
    safe_cast(split(stats.control_time, ':')[safe_offset(0)] as int64) * 60
        + safe_cast(split(stats.control_time, ':')[safe_offset(1)] as int64) as control_time_seconds
from rounds
