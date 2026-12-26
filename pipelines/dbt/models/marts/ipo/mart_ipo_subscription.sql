-- A view, so a book shows as soon as a capture stores it.
with closed as (
    -- The last bids count until 19:00, and a book read then can be some minutes old.
    select distinct captures.issue_id
    from {{ ref('stg_ipo_captures') }} as captures
    inner join {{ ref('stg_ipo_terms') }} as terms
        on captures.issue_id = terms.issue_id and terms.source_id = 'bse_public_issues'
    where
        captures.outcome in ('stored', 'unchanged')
        and captures.ran_at >= (terms.closes_on + time '19:15') at time zone 'Asia/Kolkata'
),

readings as (
    select
        *,
        (exchange_as_of at time zone 'Asia/Kolkata')::date as bidding_date,
        -- The two halves count against the row they are to make up.
        case category
            when 'non_institutional' then -1
            when 'non_institutional_above_10_lakh' then 1
            when 'non_institutional_up_to_10_lakh' then 1
        end as side
    from {{ ref('stg_ipo_subscriptions') }}
),

compared as (
    select
        *,
        max(observed_at) over book_readings as latest_observed_at,
        max(observed_at) over day_readings as day_observed_at,
        count(side) over one_reading = 3 as has_halves,
        sum(side * coalesce(shares_offered, 0)) over one_reading as offered_difference,
        sum(side * shares_bid) over one_reading as bid_difference,
        sum(side * coalesce(applications, 0)) over one_reading as application_difference
    from readings
    window
        one_reading as (partition by issue_id, source_id, book, observed_at),
        day_readings as (partition by issue_id, source_id, book, bidding_date),
        book_readings as (partition by issue_id, source_id, book)
)

select
    compared.issue_id,
    compared.source_id,
    compared.book,
    compared.category,
    compared.observed_at,
    compared.as_of_date,
    compared.exchange_as_of,
    compared.bidding_date,
    compared.shares_offered,
    compared.shares_bid,
    compared.applications,
    round(compared.shares_bid::numeric / compared.shares_offered, 4) as times_subscribed,
    compared.observed_at = compared.day_observed_at as is_last_of_day,
    compared.observed_at = compared.latest_observed_at as is_latest,
    compared.observed_at = compared.latest_observed_at
    and closed.issue_id is not null as is_closing_book,
    case
        when compared.has_halves and compared.side is not null
            then
                compared.offered_difference = 0
                and compared.bid_difference = 0
                and compared.application_difference = 0
    end as halves_agree
from compared
left join closed on compared.issue_id = closed.issue_id
