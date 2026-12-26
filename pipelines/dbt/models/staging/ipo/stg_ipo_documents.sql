select
    document_id,
    issue_id,
    kind,
    published_at,
    observed_at,
    as_of_date,
    source_id,
    pages,
    is_readable
from {{ source('public_issues', 'ipo_document') }}
where as_of_date <= '{{ var("as_of_date", "9999-12-31") }}'
