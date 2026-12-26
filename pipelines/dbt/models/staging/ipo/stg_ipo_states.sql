select
    issue_id,
    state,
    as_of_date,
    observed_at,
    source_id,
    -- The order an issue goes through them, which settles two known on one day.
    array_position(
        array[
            'drhp_filed',
            'sebi_observation',
            'rhp_filed',
            'bidding_open',
            'bidding_closed',
            'allotment',
            'listed',
            'withdrawn'
        ],
        state
    ) as state_order
from {{ source('public_issues', 'ipo_state_transition') }}
where as_of_date <= '{{ var("as_of_date", "9999-12-31") }}'
