select
    issue_id,
    source_id,
    book,
    category,
    observed_at,
    as_of_date,
    exchange_as_of,
    shares_offered,
    shares_bid,
    applications
from {{ source('public_issues', 'ipo_subscription') }}
where as_of_date <= '{{ var("as_of_date", "9999-12-31") }}'
