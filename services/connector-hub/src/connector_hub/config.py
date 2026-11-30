"""Connector-hub settings (environment). ServiceNow credentials: servicenow/config.py."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(populate_by_name=True)

    # Internal URL of the rulebook (inventory snapshots are pushed there).
    rulebook_url: str = Field(default="http://localhost:8000", validation_alias="RULEBOOK_URL")
    mapping_path: str = Field(
        default="data/config/servicenow-mapping.toml", validation_alias="SERVICENOW_MAPPING_PATH"
    )
    # Internal URL of the assessment engine (monitoring results from MLflow go there).
    assessment_engine_url: str = Field(
        default="http://localhost:8005", validation_alias="ASSESSMENT_ENGINE_URL"
    )
    mlflow_mapping_path: str = Field(
        default="data/config/mlflow-mapping.toml", validation_alias="MLFLOW_MAPPING_PATH"
    )
    # Notifications: outbox, delivery log and subscriptions (Milestone 9). Services run as
    # the app role (row-level security); migrations as the owner.
    database_url: str = Field(
        default="postgresql+psycopg://govhub:govhub@localhost:5432/connector_hub",
        validation_alias="CONNECTOR_HUB_DATABASE_URL",
    )
    migration_database_url: str = Field(
        default="", validation_alias="CONNECTOR_HUB_MIGRATION_DATABASE_URL"
    )
    # Where people open the hub (links in notifications).
    hub_url: str = Field(default="http://127.0.0.1:8004", validation_alias="HUB_PUBLIC_URL")


@lru_cache
def get_settings() -> Settings:
    return Settings()
