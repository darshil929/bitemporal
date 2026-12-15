{{ config(meta = {'dagster': {'ref': {'name': 'int_corporate_action_agreement'}}}) }}

-- A split or bonus both venues report must scale the price by the same factor. BSE's stands in the
-- series, so a disagreement means either the series or NSE's record of the day is wrong.
-- A venue can add to its record of an announced action up to the ex-date, so a day is judged once
-- the instrument has traded on or after it.
select
    days.isin,
    days.ex_date,
    days.bse_factor,
    days.nse_factor
from {{ ref('int_corporate_action_agreement') }} as days
inner join {{ ref('int_capital_action_factors') }} as factors
    on
        days.isin = factors.isin
        and days.ex_date = factors.ex_date
where
    factors.is_reached
    and days.agreement = 'differ'
