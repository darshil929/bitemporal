{{ config(meta = {'dagster': {'ref': {'name': 'mart_ipo_subscription'}}}) }}
-- The categories that are no part of another, against the total the exchange prints with them.
select
    issue_id,
    book,
    observed_at,
    sum(shares_bid) filter (where category = 'total') as total_bid,
    sum(shares_bid) filter (where category <> 'total') as categories_bid
from {{ ref('mart_ipo_subscription') }}
where
    category in (
        'institutions',
        'non_institutional',
        'retail',
        'employees',
        'shareholders',
        'policy_holders',
        'total'
    )
group by issue_id, source_id, book, observed_at
having
    sum(shares_bid) filter (where category = 'total')
    <> sum(shares_bid) filter (where category <> 'total')
    or sum(shares_offered) filter (where category = 'total')
    <> sum(shares_offered) filter (where category <> 'total')
