"""Each step of a run counts toward one stage of its progress and one part of its estimate."""

import pytest

from api.services import flow_run_estimates, flow_run_progress


@pytest.mark.parametrize(
    ("step", "stage", "part"),
    [
        ("dbt_models", "models", "models"),
        ("ipo_models", "models", "models"),
        ("daily_features", "features", "features"),
        ("instrument_identity", "identity", "other"),
    ],
)
def test_a_step_counts_toward_its_stage(step: str, stage: str, part: str) -> None:
    assert flow_run_progress.stage_of(step) == stage
    assert flow_run_estimates.stage_of(step) == part


def test_the_models_of_public_issues_failing_leave_the_market_s_models_done() -> None:
    steps = {"dbt_models", "ipo_models"}

    told = [
        flow_run_progress.stages_of(
            steps, {"dbt_models": "succeeded", "ipo_models": "failed"}, False
        ),
        flow_run_progress.stages_of(
            steps, {"dbt_models": "failed", "ipo_models": "skipped"}, False
        ),
    ]

    assert [stages[0].state for stages, _ in told] == ["done", "failed"]
