"""FastAPI application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.routing import APIRoute

from api.config import ApiSettings
from api.cross_site import refuse_cross_site
from api.db.database import Database
from api.log_format import configure_logging
from api.routers import (
    account,
    admin,
    attention,
    auth,
    data,
    health,
    instruments,
    market,
    screener,
    sessions,
    setup,
    watchlists,
)
from api.services.market_reads import MarketDataUpdating
from api.services.screener_queries import ScreenTimedOut


def operation_id(route: APIRoute) -> str:
    """The name the web client calls an operation by: its endpoint's, `ready` for `/ready`."""
    return route.name


def create_app(settings: ApiSettings | None = None) -> FastAPI:
    """The API service, holding its database connections from start to stop."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # The environment supplies the API's database URL.
        active = settings or ApiSettings()  # type: ignore[call-arg]
        configure_logging(active.log_level)
        app.state.settings = active
        app.state.database = Database(active)
        try:
            yield
        finally:
            await app.state.database.close()

    app = FastAPI(
        title="Bitemporal API",
        version="0.0.0",
        lifespan=lifespan,
        generate_unique_id_function=operation_id,
    )
    app.middleware("http")(refuse_cross_site)
    app.add_exception_handler(MarketDataUpdating, market.market_data_updating)
    app.add_exception_handler(ScreenTimedOut, screener.screen_timed_out)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(sessions.router)
    app.include_router(account.router)
    app.include_router(setup.router)
    app.include_router(market.router)
    app.include_router(data.router)
    app.include_router(instruments.router)
    app.include_router(screener.router)
    app.include_router(watchlists.router)
    app.include_router(attention.router)
    app.include_router(admin.router)
    return app


app = create_app()
