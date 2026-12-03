-- Every percentage on the insights page is a real share, and every group is
-- big enough to mean something. Returns the offending rows.
with checks as (
    select 'insight_finish_methods_by_year' as model, cast(year as string) as row_id, fights,
        least(ko_tko_pct, submission_pct, decision_pct) as low_pct,
        greatest(ko_tko_pct, submission_pct, decision_pct) as high_pct,
        abs(ko_tko_pct + submission_pct + decision_pct - 100) as rounding_gap
    from {{ ref('insight_finish_methods_by_year') }}
    union all
    select 'insight_finish_rate_by_division', weight_class, fights, finish_pct, finish_pct, 0
    from {{ ref('insight_finish_rate_by_division') }}
    union all
    select 'insight_physical_edges', insight_row_id, fights, edge_win_pct, edge_win_pct, 0
    from {{ ref('insight_physical_edges') }}
    union all
    select 'insight_striking_volume', insight_row_id, fights, volume_win_pct, volume_win_pct, 0
    from {{ ref('insight_striking_volume') }}
)

select *
from checks
where low_pct < 0
    or high_pct > 100
    or rounding_gap > 0.5
    or fights < 30
