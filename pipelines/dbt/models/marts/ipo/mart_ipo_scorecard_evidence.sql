-- Every figure behind a score, a missing one among them with its reason.
with division as (
    select * from {{ ref('int_ipo_offer_division') }}
),

parts as (
    select
        division.issue_id,
        parts.part as input,
        division.basis,
        division.document_id,
        division.document_kind,
        division.document_source_id as source_id,
        parts.read_at,
        parts.page as document_page,
        parts.quote,
        case
            when division.basis = 'shares' or parts.rupees is null then parts.shares
            else parts.rupees
        end as value,
        case
            when not parts.is_stated then null
            when division.basis = 'shares' or parts.rupees is null then 'shares'
            else 'rupees'
        end as unit,
        case when not parts.is_stated then 'offer_not_read' end as missing_reason
    from division
    inner join {{ ref('int_ipo_offer_parts') }} as parts on division.issue_id = parts.issue_id
),

prices as (
    select
        issue_id,
        'price' as input,
        price_source_id as source_id,
        price_observed_at as read_at,
        price as value,
        'rupees_per_share' as unit,
        case when price is null then 'price_not_announced' end as missing_reason
    from division
    where basis = 'price'
),

undocumented as (
    select
        division.issue_id,
        parts.input,
        division.missing_reason,
        division.as_of_timestamp as read_at
    from division
    cross join (values ('fresh_issue'), ('offer_for_sale')) as parts (input)
    where division.document_id is null
)

select
    issue_id,
    'proceeds' as component,
    input,
    value,
    unit,
    missing_reason,
    source_id,
    document_id,
    document_kind,
    document_page,
    quote,
    read_at as as_of_timestamp
from parts
union all
select
    issue_id,
    'proceeds' as component,
    input,
    value,
    unit,
    missing_reason,
    source_id,
    null as document_id,
    null as document_kind,
    null as document_page,
    null as quote,
    read_at as as_of_timestamp
from prices
union all
select
    issue_id,
    'proceeds' as component,
    input,
    null as value,
    null as unit,
    missing_reason,
    null as source_id,
    null as document_id,
    null as document_kind,
    null as document_page,
    null as quote,
    read_at as as_of_timestamp
from undocumented
