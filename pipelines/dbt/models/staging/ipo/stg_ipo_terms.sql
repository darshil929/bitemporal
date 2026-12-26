-- The latest terms each source states. A last day can be moved while bidding is open.
select distinct on (issue_id, source_id)
    issue_id,
    source_id,
    observed_at,
    as_of_date,
    opens_on,
    closes_on,
    price_low,
    price_high,
    issue_price,
    lot_size,
    minimum_shares,
    shares_offered
from {{ source('public_issues', 'ipo_terms') }}
where as_of_date <= '{{ var("as_of_date", "9999-12-31") }}'
order by issue_id asc, source_id asc, observed_at desc
