-- The latest value of each kind. A company's name is read again under other spellings.
select distinct on (issue_id, kind)
    issue_id,
    kind,
    value,
    observed_at,
    as_of_date,
    source_id
from {{ source('public_issues', 'ipo_issue_identifier') }}
where as_of_date <= '{{ var("as_of_date", "9999-12-31") }}'
order by issue_id asc, kind asc, observed_at desc, value asc
