"""Runtime configuration read from the environment."""

from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = Field(default="postgresql+psycopg://bitemporal@localhost:5432/bitemporal")
    data_env: str = Field(default="fixture", pattern="^(fixture|dev|full)$")

    @property
    def schema_name(self) -> str:
        return self.data_env


class SourceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    source_cache_dir: Path = Field(default=Path("~/bitemporal/cache"))
    source_user_agent: str = Field(default="bitemporal (personal research)")
    source_request_delay_seconds: float = Field(default=2.0, gt=0)
    # Hosts no request is sent to, separated by commas. A source on one reads what the cache holds.
    source_paused_hosts: Annotated[frozenset[str], NoDecode] = Field(default=frozenset())

    @field_validator("source_cache_dir")
    @classmethod
    def _expand_home(cls, value: Path) -> Path:
        return value.expanduser()

    @field_validator("source_paused_hosts", mode="before")
    @classmethod
    def _split_hosts(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        hosts = frozenset(host.strip().lower() for host in value.split(",") if host.strip())
        # A request is matched on its host alone, so an address or a port would pause nothing.
        named_otherwise = sorted(host for host in hosts if ":" in host or "/" in host)
        if named_otherwise:
            raise ValueError(
                f"a paused host is named without scheme, port or path: {named_otherwise}"
            )
        return hosts
