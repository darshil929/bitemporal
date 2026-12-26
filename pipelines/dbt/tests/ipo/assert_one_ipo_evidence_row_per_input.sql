{{ config(meta = {'dagster': {'ref': {'name': 'mart_ipo_scorecard_evidence'}}}) }}
select
    issue_id,
    component,
    input,
    count(*) as copies
from {{ ref('mart_ipo_scorecard_evidence') }}
group by issue_id, component, input
having count(*) > 1
