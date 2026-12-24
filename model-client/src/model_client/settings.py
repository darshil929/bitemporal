"""Where the model server listens, read from the environment."""

from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelServerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ollama_base_url: HttpUrl = Field(default=HttpUrl("http://localhost:11434"))
    # A long input on a local model takes minutes, and the first call also loads the model.
    ollama_timeout_seconds: float = Field(default=900.0, gt=0)
