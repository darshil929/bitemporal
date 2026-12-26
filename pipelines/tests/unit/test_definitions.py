"""The Dagster entry point loads, carrying the assets and the resources they ask for."""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from dagster import AssetKey, AssetSelection, Definitions, asset, define_asset_job
from dagster._core.execution.api import create_execution_plan

from pipelines.assets.ingestion.calendar import INGESTION_DAYS
from pipelines.assets.transform.dbt import SOURCE_WRITERS, dbt_models, dbt_project, ipo_models
from pipelines.definitions import defs
from pipelines.jobs import BOOTSTRAP, FLOW_TAG, SYNC, daily_sync, history_bootstrap

INGESTION = ("bse_bhavcopy", "nse_bhavcopy", "bse_delivery", "nse_delivery")


def market_assets() -> set[AssetKey]:
    """Every asset but those of the jobs that run beside the flows."""
    graph = defs.resolve_asset_graph()
    beside = {"ipo", "offer_documents"}
    return {
        key for key in graph.materializable_asset_keys if graph.get(key).group_name not in beside
    }


def test_definitions_loads() -> None:
    assert isinstance(defs, Definitions)


def test_both_venues_are_ingested_by_trading_day() -> None:
    keys = {key.to_user_string() for key in defs.resolve_asset_graph().get_all_asset_keys()}

    assert {"bse_bhavcopy", "nse_bhavcopy"} <= keys


def test_each_dbt_model_is_its_own_asset() -> None:
    """The graph then shows which table a number came from."""
    keys = {key.to_user_string() for key in defs.resolve_asset_graph().get_all_asset_keys()}

    assert {"stg_price_daily", "stg_listings", "int_venue_spread"} <= keys


def test_every_dbt_test_is_a_check_the_report_names() -> None:
    """A test reading several models names the one it checks, or a failure reports no name."""
    manifest = json.loads(dbt_project.manifest_path.read_text())
    tests = {node["name"] for key, node in manifest["nodes"].items() if key.startswith("test.")}
    checks = {key.name for key in defs.resolve_asset_graph().asset_check_keys}

    assert tests - checks == set()


def test_the_models_wait_for_the_assets_that_fill_their_sources() -> None:
    graph = defs.resolve_asset_graph()
    upstream = graph.get(AssetKey("stg_price_daily")).parent_keys

    assert AssetKey(["market", "price_daily"]) in upstream
    assert {AssetKey("bse_bhavcopy"), AssetKey("nse_bhavcopy")} <= graph.get(
        AssetKey(["market", "price_daily"])
    ).parent_keys


def test_the_daily_features_wait_for_the_models_they_read() -> None:
    parents = defs.resolve_asset_graph().get(AssetKey("daily_features")).parent_keys

    assert {
        AssetKey("int_continuous_prices"),
        AssetKey("int_capital_action_factors"),
        AssetKey("stg_trading_day"),
    } <= parents


def test_both_flows_compute_the_daily_features() -> None:
    for name in ("history_bootstrap", "daily_sync"):
        job = defs.resolve_job_def(name)

        assert AssetKey("daily_features") in job.asset_layer.selected_asset_keys


def test_both_flows_judge_watchlist_alerts_once_the_features_are_published() -> None:
    alerts = AssetKey("watchlist_alert_evaluation")

    assert (
        AssetKey("daily_feature_publication") in defs.resolve_asset_graph().get(alerts).parent_keys
    )
    for name in ("history_bootstrap", "daily_sync"):
        assert alerts in defs.resolve_job_def(name).asset_layer.selected_asset_keys


def test_the_models_wait_for_both_venues_corporate_actions() -> None:
    writers = defs.resolve_asset_graph().get(AssetKey(["market", "corporate_action"])).parent_keys

    assert {AssetKey("corporate_actions"), AssetKey("nse_corporate_actions")} <= writers


def test_every_ingestion_asset_shares_one_calendar_of_days() -> None:
    """Dagster runs assets in one job only where they share a partitions definition."""
    calendars = [defs.resolve_assets_def(name).partitions_def for name in INGESTION]

    assert calendars == [INGESTION_DAYS] * len(INGESTION)


def test_one_job_runs_every_asset_at_both_venues() -> None:
    job = define_asset_job("every_asset", selection=AssetSelection.all())

    resolved = job.resolve(asset_graph=defs.resolve_asset_graph())

    assert resolved.partitions_def == INGESTION_DAYS


def test_the_calendar_runs_from_the_first_priced_day_to_today_in_india() -> None:
    """Half past midnight in India is still the day before in UTC.

    NSE's prices are registered from 22 June 2011, and both venues publish a day's files the same
    evening, so today is a partition.
    """
    just_past_midnight = datetime(2026, 9, 27, 0, 30, tzinfo=ZoneInfo("Asia/Kolkata"))

    days = INGESTION_DAYS.get_partition_keys(current_time=just_past_midnight)

    assert days[0] == "2011-06-22"
    assert days[-1] == "2026-09-27"


def test_every_asset_finds_the_resources_it_asks_for() -> None:
    """A missing resource fails here rather than on the first partition of a backfill."""
    Definitions.validate_loadable(defs)


def test_a_run_builds_the_models_after_every_table_they_read() -> None:
    """A table held only as a source is left out of a job, which then starts the models first."""
    job = define_asset_job("every_asset", selection=AssetSelection.all())

    plan = create_execution_plan(job.resolve(asset_graph=defs.resolve_asset_graph()))

    waits_for = plan.get_step_by_key("dbt_models").get_execution_dependency_keys()
    assert waits_for == {f"market__{table}" for table in SOURCE_WRITERS}


def test_every_table_the_models_read_waits_for_its_writers() -> None:
    manifest = json.loads(dbt_project.manifest_path.read_text())
    read = {
        source["name"]
        for source in manifest["sources"].values()
        if source["source_name"] == "market"
    }

    assert read == set(SOURCE_WRITERS)


def test_the_registry_is_written_before_either_venues_prices() -> None:
    graph = defs.resolve_asset_graph()

    for venue in ("bse_bhavcopy", "nse_bhavcopy"):
        assert AssetKey("source_registry") in graph.get(AssetKey(venue)).parent_keys


@pytest.mark.parametrize(("job", "flow"), [("history_bootstrap", BOOTSTRAP), ("daily_sync", SYNC)])
def test_each_flow_runs_every_market_asset_under_its_flow_tag(job: str, flow: str) -> None:
    resolved = defs.resolve_job_def(job)

    assert resolved.tags[FLOW_TAG] == flow
    assert resolved.partitions_def == INGESTION_DAYS
    assert resolved.asset_layer.selected_asset_keys == market_assets()


@pytest.mark.parametrize("job", ["history_bootstrap", "daily_sync"])
def test_an_asset_of_another_group_stays_out_of_both_flows(job: str) -> None:
    """A job of its own can then run beside a flow, its steps and checks no part of the flow's run."""

    @asset(group_name="captures")
    def book_capture() -> None: ...

    extended = Definitions(
        assets=[*(defs.assets or []), book_capture],
        asset_checks=defs.asset_checks,
        jobs=[history_bootstrap, daily_sync],
        resources=defs.resources,
    )

    layer = extended.resolve_job_def(job).asset_layer

    assert AssetKey("book_capture") in extended.resolve_asset_graph().materializable_asset_keys
    assert layer.selected_asset_keys == defs.resolve_job_def(job).asset_layer.selected_asset_keys


def test_the_models_alone_are_in_the_group_given_to_an_asset_that_names_none() -> None:
    """Both flows run that group, so an asset naming no group would join them unnoticed."""
    graph = defs.resolve_asset_graph()
    unnamed = {
        key for key in graph.materializable_asset_keys if graph.get(key).group_name == "default"
    }

    assert unnamed == set(dbt_models.keys)


def test_the_models_of_public_issues_are_a_step_of_their_own_after_the_market_s() -> None:
    """The features wait for the market's models alone, so a public issue holds none of them back."""
    plan = create_execution_plan(defs.resolve_job_def("daily_sync"))
    waits_for = {step.key: step.get_execution_dependency_keys() for step in plan.steps}

    others = {step for step in waits_for["ipo_models"] if not step.startswith("market__")}
    assert others == {"dbt_models"}
    assert [step for step, others in waits_for.items() if "ipo_models" in others] == []
    assert AssetKey("mart_ipo_issues") in ipo_models.keys


def test_the_two_steps_share_no_model() -> None:
    """A market view replaced by a sync takes every view built on it down until its own step runs."""
    manifest = json.loads(dbt_project.manifest_path.read_text())
    issues = {key for key, node in manifest["nodes"].items() if "ipo" in node.get("tags", [])}
    models = {key for key in manifest["nodes"] if key.startswith(("model.", "seed."))}
    crossing = {
        key
        for key in models
        for parent in manifest["nodes"][key]["depends_on"].get("nodes", [])
        if parent in models and (key in issues) != (parent in issues)
    }

    assert issues & models
    assert crossing == set()


def test_every_table_a_model_of_public_issues_reads_is_read_as_of_a_date() -> None:
    """A past day is then read as it stood, whatever was learned since."""
    nodes = json.loads(dbt_project.manifest_path.read_text())["nodes"].values()
    reading = {
        node["name"]: node["raw_code"]
        for node in nodes
        if node["resource_type"] == "model"
        and "ipo" in node["tags"]
        and "source(" in node["raw_code"]
    }

    assert len([name for name in reading if name.startswith("stg_ipo_")]) == 8
    assert [name for name, code in reading.items() if 'var("as_of_date"' not in code] == []


def test_a_public_issue_failing_its_tests_only_warns() -> None:
    manifest = json.loads(dbt_project.manifest_path.read_text())
    severities = {
        node["config"]["severity"].lower()
        for key, node in manifest["nodes"].items()
        if key.startswith("test.")
        and any("_ipo_" in parent for parent in node["depends_on"]["nodes"])
    }

    assert severities == {"warn"}


def test_the_capture_job_runs_the_issue_assets_alone_and_waits_for_no_flow() -> None:
    capture = defs.resolve_job_def("ipo_capture")

    assert capture.asset_layer.selected_asset_keys == {
        AssetKey("ipo_issues"),
        AssetKey("ipo_listing_linkage"),
        AssetKey("ipo_subscription"),
        AssetKey("missed_ipo_captures"),
    }
    assert FLOW_TAG not in capture.tags


def test_the_document_job_runs_the_document_asset_alone_and_waits_for_no_flow() -> None:
    reading = defs.resolve_job_def("offer_document_reading")

    assert reading.asset_layer.selected_asset_keys == {AssetKey("offer_documents")}
    assert FLOW_TAG not in reading.tags
