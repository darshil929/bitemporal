-- Each listed company an issue's latest offer document names as a peer, with its last close before
-- bidding opens over what one of its shares earns, or holds where the issue is a lender's.
with years as (
    select
        document_id,
        max(item)::date as latest_year_end
    from {{ ref('stg_ipo_document_facts') }}
    where field = 'basic_eps'
    group by document_id
),

documents as (
    select distinct
        parts.issue_id,
        parts.document_id,
        parts.document_kind,
        parts.source_id,
        years.latest_year_end
    from {{ ref('int_ipo_offer_parts') }} as parts
    left join years on parts.document_id = years.document_id
),

businesses as (
    select document_id
    from {{ ref('stg_ipo_document_facts') }}
    where field = 'business'
),

named as (
    select
        documents.*,
        facts.item as company_name,
        bool_or(businesses.document_id is not null) as is_by_net_assets,
        max(facts.number) filter (where facts.field = 'peer_diluted_eps') as earnings,
        max(facts.number) filter (where facts.field = 'peer_net_asset_value') as net_assets,
        min(facts.page) as page,
        min(facts.quote) as quote,
        max(facts.read_at) as read_at
    from documents
    inner join {{ ref('stg_ipo_document_facts') }} as facts
        on documents.document_id = facts.document_id
    left join businesses on documents.document_id = businesses.document_id
    where facts.field like 'peer\_%'
    group by
        documents.issue_id,
        documents.document_id,
        documents.document_kind,
        documents.source_id,
        documents.latest_year_end,
        facts.item
),

-- The latest version of each action that changes what a share is a part of, and each change of
-- ISIN, which follows one. A buyback and a dividend are not counted among them.
changes as (
    select
        isin,
        ex_date
    from (
        select distinct on (isin, action_type, ex_date, qualifier, source_id)
            isin,
            action_type,
            ex_date,
            purpose,
            is_withdrawn
        from {{ source('market', 'corporate_action') }}
        where
            as_of_date <= '{{ var("as_of_date", "9999-12-31") }}'
            and action_type <> 'dividend'
        order by
            isin asc,
            action_type asc,
            ex_date asc,
            qualifier asc,
            source_id asc,
            as_of_date desc
    ) as latest
    where
        not is_withdrawn
        and (action_type <> 'unhandled' or purpose !~* '(buy *-?back|dividend)')
    union all
    select
        successor_isin as isin,
        changed_on as ex_date
    from {{ source('market', 'instrument_succession') }}
    where changed_on <= '{{ var("as_of_date", "9999-12-31") }}'
),

priced as (
    select
        named.*,
        closes.isin,
        closes.trade_date,
        closes.venue,
        closes.close,
        closes.close_as_of_date,
        exists(
            select 1
            from changes
            where
                changes.isin = closes.isin
                and changes.ex_date <= closes.trade_date
                and coalesce(changes.ex_date > named.latest_year_end, true)
        ) as has_changed_capital,
        row_number() over (
            partition by named.issue_id, closes.isin order by named.company_name
        ) as mention
    from named
    left join {{ ref('int_ipo_peer_closes') }} as closes
        on
            named.issue_id = closes.issue_id
            and named.company_name = closes.company_name
),

compared as (
    select
        *,
        case when is_by_net_assets then net_assets else earnings end as per_share,
        round(
            close / nullif(case when is_by_net_assets then net_assets else earnings end, 0), 4
        ) as ratio
    from priced
)

select
    issue_id,
    document_id,
    document_kind,
    source_id,
    page,
    quote,
    read_at,
    company_name,
    isin,
    is_by_net_assets,
    per_share,
    trade_date,
    venue,
    close,
    close_as_of_date,
    case when ratio > 0 then ratio end as ratio,
    case
        when isin is null then 'company_not_found'
        when mention > 1 then 'named_twice'
        when close is null then 'no_recent_close'
        when has_changed_capital then 'capital_changed'
        when per_share is null then 'figure_not_read'
        when per_share <= 0 then 'made_a_loss'
        when not is_by_net_assets and ratio > 100 then 'above_100_times_earnings'
    end as left_out_reason
from compared
