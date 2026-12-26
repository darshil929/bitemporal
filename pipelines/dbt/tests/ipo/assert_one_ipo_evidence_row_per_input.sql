{{ config(meta = {'dagster': {'ref': {'name': 'mart_ipo_scorecard_evidence'}}}) }}
select
    issue_id,
    component,
    input,
    item,
    count(*) as copies
from {{ ref('mart_ipo_scorecard_evidence') }}
group by issue_id, component, input, item
having count(*) > 1
