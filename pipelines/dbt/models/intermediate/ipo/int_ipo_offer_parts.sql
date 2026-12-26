-- Each part of an offer as the issue's latest offer document states it: what the company raises by
-- a fresh issue, and what its holders sell. A document stored whose offer could not be read stands
-- all the same, since the one before it can state another offer.
with latest_documents as (
    select distinct on (issue_id)
        issue_id,
        document_id,
        kind,
        published_at,
        observed_at,
        source_id
    from {{ ref('stg_ipo_documents') }}
    where kind in ('drhp', 'rhp', 'prospectus')
    order by
        issue_id asc,
        array_position(array['drhp', 'rhp', 'prospectus'], kind) desc,
        published_at desc nulls last,
        document_id desc
),

parts as (
    select 'fresh_issue' as part
    union all
    select 'offer_for_sale' as part
),

stated as (
    select
        facts.document_id,
        parts.part,
        max(facts.number) filter (where facts.field = parts.part || '_shares') as shares,
        max(
            facts.number * case facts.unit
                when '₹ million' then 1000000
                when '₹ crore' then 10000000
                when '₹ lakh' then 100000
                when '₹ lac' then 100000
            end
        ) filter (where facts.field = parts.part || '_amount') as rupees,
        -- A part an offer does not have is stated in words, and has no unit.
        bool_or(facts.unit is null) as is_none,
        min(facts.page) as page,
        min(facts.quote) as quote,
        max(facts.read_at) as read_at
    from parts
    inner join {{ ref('stg_ipo_document_facts') }} as facts
        on facts.field in (parts.part || '_shares', parts.part || '_amount')
    group by facts.document_id, parts.part
)

select
    documents.issue_id,
    parts.part,
    documents.document_id,
    documents.kind as document_kind,
    documents.published_at,
    documents.source_id,
    stated.page,
    stated.quote,
    coalesce(stated.read_at, documents.observed_at) as read_at,
    stated.document_id is not null as is_stated,
    case when stated.is_none then 0 else stated.shares end as shares,
    case when stated.is_none then 0 else stated.rupees end as rupees
from latest_documents as documents
cross join parts
left join stated
    on documents.document_id = stated.document_id and parts.part = stated.part
