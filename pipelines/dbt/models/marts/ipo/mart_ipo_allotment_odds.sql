-- One row per issue, with its odds or the reason none are stated.
with books as (
    select
        issue_id,
        max(exchange_as_of) as exchange_as_of,
        max(observed_at) as observed_at,
        max(source_id) as source_id,
        bool_or(is_closing_book) as is_closing_book,
        max(shares_offered) filter (where category = 'retail') as shares_offered,
        max(shares_bid) filter (where category = 'retail') as shares_bid,
        max(applications) filter (where category = 'retail') as applications,
        max(times_subscribed) filter (where category = 'retail') as times_subscribed
    from {{ ref('mart_ipo_subscription') }}
    where book = 'consolidated' and is_latest
    group by issue_id
),

counted as (
    select
        issues.issue_id,
        issues.board,
        issues.state,
        issues.minimum_shares,
        books.exchange_as_of,
        books.observed_at,
        books.source_id,
        books.is_closing_book,
        books.shares_offered,
        books.shares_bid,
        books.applications,
        books.times_subscribed,
        books.issue_id is not null as has_book,
        case issues.board when 'sme' then 'applications' else 'floor' end as kind,
        -- Each applicant who wins gets the smallest application, and a part of one goes to none.
        books.shares_offered / issues.minimum_shares as winners
    from {{ ref('mart_ipo_issues') }} as issues
    left join books on issues.issue_id = books.issue_id
),

compared as (
    select
        *,
        -- Applications against winners, or where none are counted the shares bid for against the
        -- shares won. Nobody can bid for less than the smallest application, so there are no more
        -- bidders than those shares would make at one each.
        case kind when 'applications' then applications else shares_bid end as asked,
        case kind when 'applications' then winners else winners * minimum_shares end as won,
        case
            when not has_book and state is null then 'bidding_not_opened'
            when not has_book then 'no_book_read'
            when shares_bid is null then 'category_not_in_book'
            when minimum_shares is null then 'smallest_application_not_stated'
            when coalesce(winners, 0) = 0 then 'nothing_set_aside'
            when shares_bid = 0 then 'no_bids_yet'
            when kind = 'applications' and coalesce(applications, 0) = 0
                then 'applications_not_counted'
        end as not_stated_reason
    from counted
)

select
    issue_id,
    board,
    not_stated_reason,
    minimum_shares,
    shares_offered,
    shares_bid,
    times_subscribed,
    applications,
    winners,
    exchange_as_of,
    observed_at,
    source_id,
    is_closing_book,
    case when not_stated_reason is null then kind end as kind,
    -- Each figure is one division of whole numbers, so that an exact one stays exact.
    case
        when not_stated_reason is null then trunc(least(1, won::numeric / nullif(asked, 0)), 6)
    end as probability,
    case
        when not_stated_reason is null then ceil(asked::numeric / nullif(won, 0))::integer
    end as one_in,
    case when not_stated_reason is null then asked <= won end as is_enough_for_all
from compared
