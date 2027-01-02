{{ config(meta = {'dagster': {'ref': {'name': 'int_ipo_financial_checks'}}}) }}
-- Each issue is asked two questions of each of three years.
select
    issue_id,
    count(*) as questions,
    count(distinct question || place) as different
from {{ ref('int_ipo_financial_checks') }}
group by issue_id
having count(*) <> 6 or count(distinct question || place) <> 6
