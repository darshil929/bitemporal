{{ config(meta = {'dagster': {'ref': {'name': 'mart_ipo_scorecard'}}}) }}
-- A score stands on inputs that are all there, and one left out names an input that is not. An
-- input without a value says why.
with inputs as (
    select
        issue_id,
        component,
        count(*) as inputs,
        count(*) filter (where missing_reason is not null) as missing,
        count(*) filter (
            where value is null and missing_reason is null and left_out_reason is null
        ) as unexplained
    from {{ ref('mart_ipo_scorecard_evidence') }}
    group by issue_id, component
)

select
    scores.issue_id,
    scores.component,
    scores.score,
    inputs.inputs,
    inputs.missing,
    inputs.unexplained
from {{ ref('mart_ipo_scorecard') }} as scores
left join inputs
    on scores.issue_id = inputs.issue_id and scores.component = inputs.component
where
    coalesce(inputs.inputs, 0) = 0
    or (scores.score is null) <> (inputs.missing > 0)
    or inputs.unexplained > 0
