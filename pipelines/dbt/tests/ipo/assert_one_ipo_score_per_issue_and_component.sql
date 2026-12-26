{{ config(meta = {'dagster': {'ref': {'name': 'mart_ipo_scorecard'}}}) }}
select
    issue_id,
    component,
    count(*) as copies
from {{ ref('mart_ipo_scorecard') }}
group by issue_id, component
having count(*) > 1
