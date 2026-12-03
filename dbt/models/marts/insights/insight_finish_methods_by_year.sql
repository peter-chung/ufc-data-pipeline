-- How UFC fights ended each year since 2001: KO/TKO, submission or decision,
-- as shares of fights that ended one of those ways (DQs and no contests are
-- left out). Before 2001 the sport had different rules and few fights a year.
select
    extract(year from event_date) as year,
    count(*) as fights,
    round(100 * countif(method_category = 'KO/TKO') / count(*), 1) as ko_tko_pct,
    round(100 * countif(method_category = 'SUB') / count(*), 1) as submission_pct,
    round(100 * countif(method_category = 'DEC') / count(*), 1) as decision_pct,
    -- The current year is still in progress.
    extract(year from max(event_date)) = extract(year from current_date()) as is_partial_year
from {{ ref('fct_fights') }}
where event_status = 'completed'
    and method_category in ('KO/TKO', 'SUB', 'DEC')
    and event_date >= '2001-01-01'
group by year
