select
    issue_id,
    board,
    previous_issue_id,
    first_seen_at
from {{ source('public_issues', 'ipo_issue') }}
where
    (first_seen_at at time zone 'Asia/Kolkata')::date
    <= '{{ var("as_of_date", "9999-12-31") }}'
