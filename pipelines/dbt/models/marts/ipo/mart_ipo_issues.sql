-- A view, so an issue and its terms read as each capture leaves them, with no model run between.
with latest_states as (
    select distinct on (issue_id)
        issue_id,
        state,
        as_of_date
    from {{ ref('stg_ipo_states') }}
    order by issue_id asc, as_of_date desc, observed_at desc, state_order desc
),

names as (
    select
        issue_id,
        max(value) filter (where kind = 'name') as company_name,
        max(value) filter (where kind = 'isin') as isin
    from {{ ref('stg_ipo_identifiers') }}
    group by issue_id
),

terms as (
    select * from {{ ref('stg_ipo_terms') }}
    where source_id = 'bse_public_issues'
)

select
    issues.issue_id,
    names.company_name,
    issues.board,
    latest_states.state,
    latest_states.as_of_date as state_as_of_date,
    terms.opens_on,
    terms.closes_on,
    terms.price_low,
    terms.price_high,
    terms.lot_size,
    terms.minimum_shares,
    terms.shares_offered,
    terms.observed_at as terms_observed_at,
    terms.source_id as terms_source_id,
    issues.first_seen_at,
    names.isin::varchar(12) as isin,
    -- The exchange states one price as a band of the same price twice.
    coalesce(
        terms.issue_price, case when terms.price_low = terms.price_high then terms.price_high end
    ) as issue_price,
    terms.minimum_shares * coalesce(terms.issue_price, terms.price_high) as application_amount
from {{ ref('stg_ipo_issues') }} as issues
left join latest_states on issues.issue_id = latest_states.issue_id
left join names on issues.issue_id = names.issue_id
left join terms on issues.issue_id = terms.issue_id
