-- Share of fights ending inside the distance (KO/TKO or submission), by
-- weight class, over the last five years. Divisions with fewer than 100
-- fights in that window (catchweights, women's featherweight) are left out.
select
    weight_class,
    count(*) as fights,
    round(100 * countif(method_category != 'DEC') / count(*), 1) as finish_pct
from {{ ref('fct_fights') }}
where event_status = 'completed'
    and method_category in ('KO/TKO', 'SUB', 'DEC')
    and event_date >= date_sub(current_date(), interval 5 year)
    and weight_class != 'Catch Weight'
group by weight_class
having count(*) >= 100
