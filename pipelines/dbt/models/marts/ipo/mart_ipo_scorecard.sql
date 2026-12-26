-- One row per issue and component. No total is made of them.
with proceeds as (
    select
        issue_id,
        board,
        missing_reason,
        as_of_timestamp,
        -- A part that is there is never rounded away.
        case
            when company_share in (0, 1) then (100 * company_share)::integer
            else least(99, greatest(1, round(100 * company_share)))::integer
        end as score
    from {{ ref('int_ipo_offer_division') }}
)

select
    issue_id,
    board as model,
    missing_reason as not_scored_reason,
    as_of_timestamp,
    'proceeds' as component,
    1 as definition_version,
    'provisional' as weight_status,
    0.25::numeric(3, 2) as weight,
    'The part of the money raised that goes to the company, through a fresh issue of shares, out '
    || 'of 100. The rest goes to holders selling their shares. Where one part is stated in rupees '
    || 'and the other in shares, the shares are taken at the top of the price band, or at the '
    || 'one price of an issue without a band.' as definition,
    case when missing_reason is null then score end as score,
    case
        when missing_reason is not null then null
        when score = 0
            then 'The company receives none of the money: it goes to holders selling their shares.'
        when score = 100 then 'The company receives all of the money.'
        else
            score || '% of the money goes to the company and ' || (100 - score)
            || '% to holders selling their shares.'
    end as summary
from proceeds
