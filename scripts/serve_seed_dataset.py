"""Serves the API over the committed seed dataset, in a throwaway database of its own.

The application in front of it holds no account and no list, with the daily features published for
the dataset's last day. The database goes when the process ends.
"""

import argparse
import logging
import secrets
import signal
import sys
from pathlib import Path

import psycopg
import uvicorn
from psycopg import sql
from sqlalchemy.engine import make_url
from testcontainers.community.postgres import PostgresContainer

from api.config import ApiSettings
from api.main import create_app

FIXTURES = Path(__file__).resolve().parents[1] / "pipelines" / "tests"
API_ROLE = "bitemporal_api"


def api_address(dsn: str) -> str:
    """The database's address for the API's role, which the migrations create with no password."""
    password = secrets.token_urlsafe()
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(
            sql.SQL("alter role {} password {}").format(
                sql.Identifier(API_ROLE), sql.Literal(password)
            )
        )
    address = make_url(dsn).set(username=API_ROLE, password=password)
    return address.render_as_string(hide_password=False)


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    port = parser.parse_args().port

    # The fixture loader sits beside its data in the test tree, outside every installed package.
    sys.path.insert(0, str(FIXTURES))
    from fixtures.database import POSTGRES_IMAGE, SEED_SCHEMA, build_seed_dataset
    from fixtures.loader import load_seed

    # A stop leaves through the container's exit, which removes it.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with PostgresContainer(POSTGRES_IMAGE, driver=None) as container:
        dsn = container.get_connection_url()
        load_seed(dsn)
        build_seed_dataset(dsn)
        settings = ApiSettings(
            api_database_url=api_address(dsn),
            data_env=SEED_SCHEMA,
            # The pages are served over plain http, where a browser discards a secure cookie.
            session_cookie_secure=False,
        )
        uvicorn.run(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
