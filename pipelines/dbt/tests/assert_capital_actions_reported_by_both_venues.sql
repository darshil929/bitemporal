{{ config(
    severity = 'warn',
    meta = {'dagster': {'ref': {'name': 'int_corporate_action_agreement'}}},
) }}

-- A count-changing action one venue reports and the other does not, for an instrument listed at
-- both that day. A day NSE reports alone scales the series only where the prices confirm it, which
-- int_capital_action_factors records.
-- A venue can add to its record of an announced action up to the ex-date, so a day is judged once
-- the instrument has traded on or after it.
select
    days.isin,
    days.ex_date,
    days.agreement,
    days.bse_factor,
    days.nse_factor
from {{ ref('int_corporate_action_agreement') }} as days
inner join {{ ref('int_capital_action_factors') }} as factors
    on
        days.isin = factors.isin
        and days.ex_date = factors.ex_date
where
    factors.is_reached
    and days.agreement in ('bse_only', 'nse_only')
