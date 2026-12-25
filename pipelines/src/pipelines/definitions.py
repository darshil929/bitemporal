"""Dagster entry point exposing the asset definitions."""

from dagster import (
    Definitions,
    load_asset_checks_from_package_module,
    load_assets_from_package_module,
)
from dagster_dbt import DbtCliResource

from pipelines import assets, checks
from pipelines.assets.transform.dbt import dbt_project, table_assets
from pipelines.flow_requests import flow_request_sensor
from pipelines.flow_run_monitoring import flow_run_sensor
from pipelines.jobs import daily_sync, history_bootstrap, ipo_capture, offer_document_reading
from pipelines.resources import (
    Bhavcopies,
    CorporateActions,
    Database,
    Deliveries,
    IssueBooks,
    NseActions,
    NseLists,
    OfferDocuments,
    PublicIssues,
    ScripLists,
)
from pipelines.schedules import (
    daily_sync_schedule,
    ipo_capture_schedule,
    offer_document_schedule,
)

defs = Definitions(
    assets=[*load_assets_from_package_module(assets), *table_assets()],
    asset_checks=load_asset_checks_from_package_module(checks),
    jobs=[history_bootstrap, daily_sync, ipo_capture, offer_document_reading],
    schedules=[daily_sync_schedule, ipo_capture_schedule, offer_document_schedule],
    sensors=[flow_request_sensor, flow_run_sensor],
    resources={
        "database": Database(),
        "bhavcopies": Bhavcopies(),
        "actions": CorporateActions(),
        "nse_actions": NseActions(),
        "deliveries": Deliveries(),
        "scrip_lists": ScripLists(),
        "nse_lists": NseLists(),
        "public_issues": PublicIssues(),
        "issue_books": IssueBooks(),
        "offer_documents": OfferDocuments(),
        "dbt": DbtCliResource(project_dir=dbt_project),
    },
)
