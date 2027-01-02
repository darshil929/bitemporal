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
),

valuation as (
    select
        *,
        -- Neither end is ever reached by a price above nothing.
        least(
            99, greatest(1, round(100 * middle_ratio / (middle_ratio + company_ratio)))
        )::integer as score
    from {{ ref('int_ipo_valuation') }}
),

record as (
    select
        issue_id,
        board,
        count(*) filter (where question = 'profit' and is_met) as profits,
        count(*) filter (where question = 'cash_from_operations' and is_met) as cash_years,
        max(read_at) as as_of_timestamp,
        -- A lender is told as one before what was not read of it.
        coalesce(
            min(missing_reason) filter (where missing_reason <> 'figures_not_read'),
            min(missing_reason)
        ) as missing_reason
    from {{ ref('int_ipo_financial_checks') }}
    group by issue_id, board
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
union all
select
    issue_id,
    board as model,
    missing_reason as not_scored_reason,
    as_of_timestamp,
    'valuation' as component,
    1 as definition_version,
    'provisional' as weight_status,
    0.25::numeric(3, 2) as weight,
    'The issue''s price against the listed companies its offer document names, in times yearly '
    || 'profit, or in times net assets for a lender or an insurer: 100 x M / (M + P), P being the '
    || 'issue at the top of its price band, or at its one price, with the shares the offer adds, '
    || 'and M the middle of the named companies at their last close before bidding opens. 50 is '
    || 'the same price as the middle one, and above 50 is cheaper. A company that made a loss, '
    || 'stands above 100 times its earnings or changed its capital since is left out, and three '
    || 'are needed. The company and its bankers chose these peers. No independent party did, and '
    || 'other peers could give a different score.'
        as definition,
    case when missing_reason is null then score end as score,
    case
        when missing_reason is null
            then
                'The issue costs ' || round(company_ratio, 1)
                || case
                    when is_by_net_assets then ' times its net assets'
                    else ' times its yearly profit'
                end
                || ', and the middle of the ' || compared_peers || ' companies compared '
                || round(middle_ratio, 1) || ' times.'
                || case
                    when named_peers > compared_peers
                        then
                            ' ' || named_peers - compared_peers || ' of the ' || named_peers
                            || ' it names ' || case
                                when named_peers - compared_peers = 1 then 'is' else 'are'
                            end || ' left out.'
                    else ''
                end
    end as summary
from valuation
union all
select
    issue_id,
    board as model,
    missing_reason as not_scored_reason,
    as_of_timestamp,
    'financial_record' as component,
    1 as definition_version,
    'provisional' as weight_status,
    0.25::numeric(3, 2) as weight,
    'The part of six questions answered yes, out of 100: whether the company made a profit for its '
    || 'shareholders in each of its last three full financial years, and whether its operations '
    || 'brought in cash in each of them. Where the amount of a profit is not proved, the earnings '
    || 'of a share tell it from a loss. The size of a profit or of a sum of cash is not weighed, '
    || 'and a figure a little below zero counts as one far below. A draft prospectus alone is not '
    || 'scored, nor is a lender or an insurer, whose cash moves with what it lends or with '
    || 'premiums and claims.' as definition,
    case when missing_reason is null then round(100.0 * (profits + cash_years) / 6)::integer end
        as score,
    case
        when missing_reason is null
            then
                'A profit in ' || profits || ' of the last 3 financial years, and cash from '
                || 'operations in ' || cash_years || '.'
    end as summary
from record
