-- Two questions of each of the last three financial years of a company, as its latest offer
-- document states them: whether it made a profit, and whether its operations brought in cash.
with documents as (
    select
        issue_id,
        document_id,
        document_kind,
        source_id,
        max(read_at) as read_at
    from {{ ref('int_ipo_offer_parts') }}
    group by issue_id, document_id, document_kind, source_id
),

facts as (
    select * from {{ ref('stg_ipo_document_facts') }}
),

businesses as (
    select document_id
    from facts
    where field = 'business'
),

-- The place of a year is how long it is before the latest, so one that is missing leaves a gap.
years as (
    select
        document_id,
        item as year_end,
        1 + extract(year from max(item::date) over (partition by document_id))
        - extract(year from item::date) as place
    from facts
    where field = 'basic_eps'
),

asked as (
    select
        issues.issue_id,
        issues.board,
        issues.first_seen_at,
        documents.document_id,
        documents.document_kind,
        documents.source_id,
        documents.read_at as document_read_at,
        questions.question,
        places.place,
        years.year_end,
        businesses.document_id is not null as is_by_net_assets
    from {{ ref('mart_ipo_issues') }} as issues
    cross join (values ('profit'), ('cash_from_operations')) as questions (question)
    cross join generate_series(1, 3) as places (place)
    left join documents on issues.issue_id = documents.issue_id
    left join businesses on documents.document_id = businesses.document_id
    left join years on documents.document_id = years.document_id and places.place = years.place
),

-- A profit whose amount is not proved, or is rounded to nothing, is told from a loss by the
-- earnings of a share. A figure rounded to nothing tells neither.
figures as (
    select
        document_id,
        item as year_end,
        page,
        quote,
        read_at,
        field = 'basic_eps' as is_by_share,
        case field when 'cash_from_operations' then field else 'profit' end as question,
        case when field = 'basic_eps' then number else rupees end as value
    from facts
    where field in ('profit', 'earlier_profit', 'basic_eps', 'cash_from_operations')
),

answers as (
    select distinct on (document_id, year_end, question)
        document_id,
        year_end,
        question,
        value,
        page,
        quote,
        read_at,
        case when is_by_share then 'rupees_per_share' else 'rupees' end as unit
    from figures
    where value <> 0
    order by document_id asc, year_end asc, question asc, is_by_share asc
),

answered as (
    select
        asked.*,
        answers.value,
        answers.unit,
        answers.page,
        answers.quote,
        answers.read_at,
        case
            when asked.document_id is null then 'no_offer_document'
            -- The years of a draft can be a year and more behind those of the prospectus.
            when asked.document_kind = 'drhp' then 'draft_alone'
            -- The cash of these moves with what they lend, or with premiums and claims.
            when asked.is_by_net_assets and asked.question = 'cash_from_operations'
                then 'lender_or_insurer'
            when answers.value is null then 'figures_not_read'
        end as missing_reason
    from asked
    left join answers
        on
            asked.document_id = answers.document_id
            and asked.year_end = answers.year_end
            and asked.question = answers.question
)

select
    issue_id,
    board,
    question,
    place,
    year_end::date as year_end,
    document_id,
    document_kind,
    source_id,
    missing_reason,
    case when missing_reason is null then value end as value,
    case when missing_reason is null then unit end as unit,
    case when missing_reason is null then page end as page,
    case when missing_reason is null then quote end as quote,
    case when missing_reason is null then value > 0 end as is_met,
    coalesce(read_at, document_read_at, first_seen_at) as read_at
from answered
