-- Per-round stats for each fighter, with the event date and status so
-- consumers can filter the same way as fct_fights (e.g. a nightly window,
-- or leaving out cancelled events).
select
    r.*,
    e.event_date,
    e.event_status
from {{ ref('stg_events__fight_rounds') }} as r
left join {{ ref('stg_events') }} as e
    on r.event_id = e.event_id
