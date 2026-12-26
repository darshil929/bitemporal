-- How the money raised divides between the company and the holders who sell, with the figures it is
-- worked out from or the reason it cannot be.
with offers as (
    select
        issue_id,
        max(document_id) as document_id,
        max(document_kind) as document_kind,
        max(source_id) as document_source_id,
        max(read_at) as document_read_at,
        bool_and(is_stated) as is_stated,
        max(shares) filter (where part = 'fresh_issue') as fresh_shares,
        max(rupees) filter (where part = 'fresh_issue') as fresh_rupees,
        max(shares) filter (where part = 'offer_for_sale') as sold_shares,
        max(rupees) filter (where part = 'offer_for_sale') as sold_rupees
    from {{ ref('int_ipo_offer_parts') }}
    group by issue_id
),

compared as (
    select
        issues.issue_id,
        issues.board,
        issues.first_seen_at,
        issues.terms_observed_at,
        issues.terms_source_id,
        offers.document_id,
        offers.document_kind,
        offers.document_source_id,
        offers.document_read_at,
        offers.is_stated,
        offers.fresh_shares,
        offers.fresh_rupees,
        offers.sold_shares,
        offers.sold_rupees,
        coalesce(issues.issue_price, issues.price_high) as price,
        -- Two parts in one measure are compared in it. A price is needed only between two measures.
        case
            when offers.fresh_rupees is not null and offers.sold_rupees is not null then 'rupees'
            when offers.fresh_shares is not null and offers.sold_shares is not null then 'shares'
            when offers.is_stated then 'price'
        end as basis
    from {{ ref('mart_ipo_issues') }} as issues
    left join offers on issues.issue_id = offers.issue_id
),

valued as (
    select
        *,
        case basis
            when 'rupees' then fresh_rupees
            when 'shares' then fresh_shares
            when 'price' then coalesce(fresh_rupees, fresh_shares * price)
        end as fresh_value,
        case basis
            when 'rupees' then sold_rupees
            when 'shares' then sold_shares
            when 'price' then coalesce(sold_rupees, sold_shares * price)
        end as sold_value
    from compared
)

select
    issue_id,
    board,
    document_id,
    document_kind,
    document_source_id,
    document_read_at,
    basis,
    fresh_value,
    sold_value,
    case when basis = 'price' then price end as price,
    case when basis = 'price' then terms_source_id end as price_source_id,
    case when basis = 'price' then terms_observed_at end as price_observed_at,
    fresh_value / nullif(fresh_value + sold_value, 0) as company_share,
    case
        when document_id is null then 'no_offer_document'
        when not is_stated then 'offer_not_read'
        when fresh_value is null or sold_value is null then 'price_not_announced'
        when fresh_value + sold_value = 0 then 'offer_not_read'
    end as missing_reason,
    greatest(
        document_read_at,
        case when basis = 'price' then terms_observed_at end,
        case when document_id is null then first_seen_at end
    ) as as_of_timestamp
from valued
