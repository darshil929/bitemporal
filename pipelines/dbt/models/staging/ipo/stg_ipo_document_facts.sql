-- The values rules read, of the newest reader that kept any of the document. A value that reader
-- refused is not taken from an older one.
with numbered as (
    select
        *,
        -- A rule's readers are numbered. Any other name is no version of one.
        case when reader_version ~ '^[0-9]+$' then reader_version::integer end as reader_number
    from {{ source('public_issues', 'ipo_document_fact') }}
    where read_by = 'rule' and as_of_date <= '{{ var("as_of_date", "9999-12-31") }}'
),

ranked as (
    select
        *,
        max(reader_number) over (partition by document_id) as newest_reader
    from numbered
)

select
    document_id,
    field,
    item,
    value,
    unit,
    page,
    quote,
    as_of_date,
    read_at,
    case
        when value ~ '^[0-9][0-9,]*(\.[0-9]+)?$' then replace(value, ',', '')::numeric
    end as number
from ranked
where reader_number = newest_reader
