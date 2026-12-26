-- The price of each issue over what the company earns, or over what it holds where it is a lender,
-- beside the middle one of the listed companies its offer document names. All its shares are
-- counted, those the offer adds among them.
with offers as (
    select
        issue_id,
        document_id,
        document_kind,
        source_id as document_source_id,
        read_at,
        shares,
        rupees
    from {{ ref('int_ipo_offer_parts') }}
    where part = 'fresh_issue'
),

figures as (
    select
        document_id,
        bool_or(field = 'business') as is_by_net_assets,
        max(number) filter (where field = 'shares_before_offer') as shares_before,
        max(rupees) filter (where field = 'profit') as profit,
        max(rupees) filter (where field = 'net_asset_value') as net_assets_per_share,
        bool_or(field = 'listed_peers') as has_no_listed_peers,
        bool_or(field = 'unread_peers') as has_unread_peers,
        max(read_at) as read_at
    from {{ ref('stg_ipo_document_facts') }}
    group by document_id
),

peers as (
    select
        issue_id,
        count(*) as named_peers,
        count(*) filter (where left_out_reason is null) as compared_peers,
        max(close_as_of_date) as closes_as_of_date,
        percentile_cont(0.5) within group (
            order by case when left_out_reason is null then ratio end
        ) as middle_ratio
    from {{ ref('int_ipo_peers') }}
    group by issue_id
),

counted as (
    select
        issues.issue_id,
        issues.board,
        issues.first_seen_at,
        issues.terms_observed_at,
        issues.terms_source_id,
        offers.document_id,
        offers.document_kind,
        offers.document_source_id,
        figures.shares_before,
        figures.profit,
        figures.net_assets_per_share,
        peers.closes_as_of_date,
        round(peers.middle_ratio::numeric, 4) as middle_ratio,
        coalesce(issues.issue_price, issues.price_high) as price,
        coalesce(figures.is_by_net_assets, false) as is_by_net_assets,
        coalesce(figures.has_no_listed_peers, false) as has_no_listed_peers,
        coalesce(figures.has_unread_peers, false) as has_unread_peers,
        coalesce(peers.named_peers, 0) as named_peers,
        coalesce(peers.compared_peers, 0) as compared_peers,
        greatest(offers.read_at, figures.read_at) as document_read_at,
        coalesce(
            offers.shares, round(offers.rupees / coalesce(issues.issue_price, issues.price_high))
        ) as fresh_shares,
        coalesce(
            offers.rupees, offers.shares * coalesce(issues.issue_price, issues.price_high)
        ) as fresh_rupees
    from {{ ref('mart_ipo_issues') }} as issues
    left join offers on issues.issue_id = offers.issue_id
    left join figures on offers.document_id = figures.document_id
    left join peers on issues.issue_id = peers.issue_id
),

compared as (
    select
        *,
        round(
            case
                when is_by_net_assets and net_assets_per_share > 0
                    then
                        price * (shares_before + fresh_shares)
                        / nullif(net_assets_per_share * shares_before + fresh_rupees, 0)
                when not is_by_net_assets and profit > 0
                    then price * (shares_before + fresh_shares) / profit
            end, 4
        ) as company_ratio
    from counted
),

explained as (
    select
        *,
        case
            when document_id is null then 'no_offer_document'
            -- The years of a draft can be a year and more behind those of the prospectus.
            when document_kind = 'drhp' then 'draft_alone'
            when price is null then 'price_not_announced'
            when not is_by_net_assets and profit <= 0 then 'company_made_a_loss'
            when is_by_net_assets and net_assets_per_share <= 0 then 'net_assets_below_zero'
            when company_ratio is null then 'figures_not_read'
        end as company_missing_reason,
        case
            when document_id is null then 'no_offer_document'
            when has_no_listed_peers then 'no_listed_peers'
            when has_unread_peers or named_peers = 0 then 'peers_not_read'
            when compared_peers < 3 then 'fewer_than_three_peers'
        end as peers_missing_reason
    from compared
)

select
    issue_id,
    board,
    document_id,
    document_kind,
    document_source_id,
    document_read_at,
    is_by_net_assets,
    price,
    terms_source_id as price_source_id,
    terms_observed_at as price_observed_at,
    shares_before,
    fresh_shares,
    profit,
    net_assets_per_share,
    named_peers,
    compared_peers,
    company_missing_reason,
    peers_missing_reason,
    case when company_missing_reason is null then company_ratio end as company_ratio,
    case when peers_missing_reason is null then middle_ratio end as middle_ratio,
    -- What the document states of itself is told before what could not be read of it.
    case
        when
            company_missing_reason = 'figures_not_read' and peers_missing_reason = 'no_listed_peers'
            then peers_missing_reason
        else coalesce(company_missing_reason, peers_missing_reason)
    end as missing_reason,
    greatest(
        document_read_at,
        terms_observed_at,
        -- The end of the day a close is dated, since the hour it was published is not held.
        (closes_as_of_date + 1)::timestamp at time zone 'Asia/Kolkata',
        case when document_id is null then first_seen_at end
    ) as as_of_timestamp
from explained
