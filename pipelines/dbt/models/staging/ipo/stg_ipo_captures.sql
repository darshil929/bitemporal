select
    issue_id,
    scheduled_at,
    ran_at,
    outcome
from {{ source('public_issues', 'ipo_capture_run') }}
where
    (coalesce(ran_at, recorded_at) at time zone 'Asia/Kolkata')::date
    <= '{{ var("as_of_date", "9999-12-31") }}'
