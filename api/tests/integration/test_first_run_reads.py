"""On a database first-run preparation left, the setup reads an empty history and requests all of it."""

from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import datetime

import httpx
import pytest

from api.config import ApiSettings
from api.services import data_status
from api.services.data_status import INDIA

pytestmark = pytest.mark.anyio

StartApi = Callable[[ApiSettings], AbstractAsyncContextManager[httpx.AsyncClient]]


async def test_the_setup_reads_an_empty_history_and_requests_all_of_it(
    first_run_prepared: Sequence[str],
    start_api: StartApi,
    migrated_settings: ApiSettings,
    admin_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 11, 10, 21, 0, tzinfo=INDIA)
    monkeypatch.setattr(data_status, "india_now", lambda: now)
    changing = admin_headers | {"Sec-Fetch-Site": "same-origin"}
    async with start_api(migrated_settings) as api:
        status = (await api.get("/data/status", headers=admin_headers)).json()
        estimate = (await api.get("/data/bootstrap/estimate", headers=admin_headers)).json()
        requested = await api.post("/data/bootstrap", headers=changing)

    assert (status["state"], status["published_day"], status["running"]) == (
        "unknown",
        None,
        None,
    )
    assert [(window["first_day"], window["last_day"]) for window in estimate["windows"]] == [
        ("2024-11-11", "2026-11-10"),
        ("2011-06-22", "2024-11-10"),
    ]
    assert estimate["fixed"] is None
    added = requested.json()
    assert requested.status_code == 202
    assert (added["flow"], added["first_day"], added["last_day"]) == (
        "bootstrap",
        "2011-06-22",
        "2026-11-10",
    )
