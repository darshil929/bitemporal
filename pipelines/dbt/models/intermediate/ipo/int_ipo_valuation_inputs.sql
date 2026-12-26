-- Every figure behind the price of an issue against the listed companies its offer document names:
-- those of the company itself, then three of each of the others.
with valuation as (
    select * from {{ ref('int_ipo_valuation') }}
),

facts as (
    select * from {{ ref('stg_ipo_document_facts') }}
    where field in ('shares_before_offer', 'profit', 'net_asset_value')
),

company as (
    select
        valuation.issue_id,
        inputs.input,
        inputs.value,
        inputs.unit,
        valuation.document_source_id as source_id,
        valuation.document_id,
        valuation.document_kind,
        facts.page as document_page,
        facts.quote,
        case when facts.item <> '' then facts.item::date end as period_date,
        coalesce(facts.read_at, valuation.document_read_at, valuation.as_of_timestamp) as read_at,
        case
            when valuation.document_id is null then 'no_offer_document'
            when inputs.value is null then 'figures_not_read'
        end as missing_reason
    from valuation
    cross join
        lateral (
            values
            ('shares_before_offer', valuation.shares_before, 'shares', true),
            ('profit', valuation.profit, 'rupees', not valuation.is_by_net_assets),
            (
                'net_asset_value',
                valuation.net_assets_per_share,
                'rupees_per_share',
                valuation.is_by_net_assets
            )
        ) as inputs (input, value, unit, is_used)
    left join facts
        on valuation.document_id = facts.document_id and inputs.input = facts.field
    where inputs.is_used
),

fresh as (
    select
        valuation.issue_id,
        valuation.document_source_id,
        valuation.document_id,
        valuation.document_kind,
        parts.page,
        parts.quote,
        coalesce(parts.shares, parts.rupees) as value,
        case
            when parts.shares is not null then 'shares' when parts.rupees is not null then 'rupees'
        end as unit,
        coalesce(parts.read_at, valuation.as_of_timestamp) as read_at,
        case
            when valuation.document_id is null then 'no_offer_document'
            when coalesce(parts.shares, parts.rupees) is null then 'figures_not_read'
        end as missing_reason
    from valuation
    left join {{ ref('int_ipo_offer_parts') }} as parts
        on valuation.issue_id = parts.issue_id and parts.part = 'fresh_issue'
),

peers as (
    select
        peers.issue_id,
        inputs.input,
        peers.company_name,
        inputs.value,
        inputs.unit,
        inputs.period_date,
        inputs.left_out_reason,
        inputs.source_id,
        inputs.document_id,
        inputs.read_at,
        case when inputs.document_id is not null then peers.document_kind end as document_kind,
        case when inputs.document_id is not null then peers.page end as document_page,
        case when inputs.document_id is not null then peers.quote end as quote
    from {{ ref('int_ipo_peers') }} as peers
    cross join
        lateral (
            values
            (
                'peer_close',
                peers.close,
                'rupees_per_share',
                peers.trade_date,
                null,
                lower(peers.venue) || '_bhavcopy_equity',
                null,
                (peers.close_as_of_date + 1)::timestamp at time zone 'Asia/Kolkata',
                peers.close is not null
            ),
            (
                case
                    when peers.is_by_net_assets then 'peer_net_asset_value' else 'peer_earnings'
                end,
                peers.per_share,
                'rupees_per_share',
                null,
                null,
                peers.source_id,
                peers.document_id,
                peers.read_at,
                peers.per_share is not null
            ),
            (
                'peer_ratio',
                peers.ratio,
                'times',
                peers.trade_date,
                peers.left_out_reason,
                null,
                null,
                greatest(
                    peers.read_at,
                    (peers.close_as_of_date + 1)::timestamp at time zone 'Asia/Kolkata'
                ),
                true
            )
        )
            as inputs (
                input,
                value,
                unit,
                period_date,
                left_out_reason,
                source_id,
                document_id,
                read_at,
                is_used
            )
    where inputs.is_used
)

select
    issue_id,
    'price' as input,
    '' as item,
    price as value,
    'rupees_per_share' as unit,
    null::date as period_date,
    null as left_out_reason,
    price_source_id as source_id,
    null::bigint as document_id,
    null as document_kind,
    null::integer as document_page,
    null as quote,
    coalesce(price_observed_at, as_of_timestamp) as read_at,
    case when price is null then 'price_not_announced' end as missing_reason
from valuation
union all
select
    issue_id,
    input,
    '' as item,
    value,
    unit,
    period_date,
    null as left_out_reason,
    source_id,
    document_id,
    document_kind,
    document_page,
    quote,
    read_at,
    missing_reason
from company
union all
select
    issue_id,
    'fresh_issue' as input,
    '' as item,
    value,
    unit,
    null as period_date,
    null as left_out_reason,
    document_source_id as source_id,
    document_id,
    document_kind,
    page as document_page,
    quote,
    read_at,
    missing_reason
from fresh
union all
select
    issue_id,
    'company_ratio' as input,
    '' as item,
    company_ratio as value,
    'times' as unit,
    null as period_date,
    null as left_out_reason,
    null as source_id,
    null as document_id,
    null as document_kind,
    null as document_page,
    null as quote,
    as_of_timestamp as read_at,
    company_missing_reason as missing_reason
from valuation
union all
select
    issue_id,
    'middle_ratio' as input,
    '' as item,
    middle_ratio as value,
    'times' as unit,
    null as period_date,
    null as left_out_reason,
    null as source_id,
    null as document_id,
    null as document_kind,
    null as document_page,
    null as quote,
    as_of_timestamp as read_at,
    peers_missing_reason as missing_reason
from valuation
union all
select
    issue_id,
    input,
    company_name as item,
    value,
    unit,
    period_date,
    left_out_reason,
    source_id,
    document_id,
    document_kind,
    document_page,
    quote,
    read_at,
    null as missing_reason
from peers
