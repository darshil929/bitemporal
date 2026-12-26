-- The shares of each company an issue's latest offer document names as a peer, with their last
-- close before bidding opens. The market's tables are read and not its models, whose views a sync
-- drops while it rebuilds them.
with named as (
    select distinct
        parts.issue_id,
        issues.opens_on,
        facts.item as company_name
    from {{ ref('int_ipo_offer_parts') }} as parts
    inner join {{ ref('mart_ipo_issues') }} as issues on parts.issue_id = issues.issue_id
    inner join {{ ref('stg_ipo_document_facts') }} as facts
        on parts.document_id = facts.document_id
    where facts.field like 'peer\_%'
),

successions as (
    select
        predecessor_isin,
        changed_on
    from {{ source('market', 'instrument_succession') }}
    where changed_on <= '{{ var("as_of_date", "9999-12-31") }}'
),

-- A company can have had several ISINs, and share its name with one no longer listed. Its shares
-- are those that traded before bidding opened. A name two companies then traded under is neither's.
closes as (
    select
        named.issue_id,
        named.company_name,
        companies.isin,
        latest.trade_date,
        latest.venue,
        latest.close,
        latest.as_of_date as close_as_of_date
    from named
    inner join {{ ref('int_ipo_peer_companies') }} as companies
        on named.company_name = companies.company_name
    left join lateral (
        select
            prices.trade_date,
            prices.venue,
            prices.close,
            prices.as_of_date
        from {{ source('market', 'price_daily') }} as prices
        where
            prices.isin = companies.isin
            and prices.close > 0
            and prices.trade_date < named.opens_on
            and prices.trade_date >= named.opens_on - 20
            and prices.as_of_date <= '{{ var("as_of_date", "9999-12-31") }}'
            and (
                select days.is_complete
                from {{ source('market', 'trading_day') }} as days
                where
                    days.venue = prices.venue
                    and days.trade_date = prices.trade_date
                    and days.as_of_date <= '{{ var("as_of_date", "9999-12-31") }}'
                order by days.as_of_date desc
                limit 1
            )
        -- The latest day, and NSE's close of it before BSE's.
        order by prices.trade_date desc, prices.venue desc, prices.as_of_date desc
        limit 1
    ) as latest on true
    where not exists (
        select 1 from successions
        where
            successions.predecessor_isin = companies.isin
            and successions.changed_on < named.opens_on
    )
),

counted as (
    select
        *,
        count(*) over (partition by issue_id, company_name) as found,
        count(close) over (partition by issue_id, company_name) as traded,
        row_number() over (
            partition by issue_id, company_name order by close is null, isin
        ) as place
    from closes
)

select
    issue_id,
    company_name,
    isin,
    trade_date,
    venue,
    close,
    close_as_of_date
from counted
where place = 1 and (traded = 1 or found = 1)
