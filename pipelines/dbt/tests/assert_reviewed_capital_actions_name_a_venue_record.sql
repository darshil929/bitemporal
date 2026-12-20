{{ config(meta = {'dagster': {'ref': {'name': 'reviewed_capital_actions'}}}) }}

-- A reviewed action of an instrument the history holds stands for a venue's record of that kind of
-- action on that day, or a text naming it, and is listed in its place. One standing for no record
-- would apply terms to a day on which neither venue records that action. A day is asked for only
-- inside the stored history: a history loaded from a later day holds neither venue's record of an
-- earlier one.
with held as (
    select
        min(trade_date) as first_day,
        max(trade_date) as last_day
    from {{ ref('stg_trading_day') }}
)

select
    reviewed.isin,
    reviewed.ex_date,
    reviewed.action_type
from {{ ref('reviewed_capital_actions') }} as reviewed
inner join {{ ref('int_instrument_lineage') }} as lineage on reviewed.isin = lineage.isin
inner join held on reviewed.ex_date between held.first_day and held.last_day
where
    reviewed.reviewed_on <= '{{ var("as_of_date", "9999-12-31") }}'
    and not exists (
        select 1 from {{ ref('mart_corporate_actions') }} as listed
        where
            listed.isin = lineage.current_isin
            and listed.ex_date = reviewed.ex_date
            and listed.action_type = reviewed.action_type
            and listed.is_reviewed
    )
