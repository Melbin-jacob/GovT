"""Runtime configuration, read from environment variables (prefix ``RULEBOOK_``)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RULEBOOK_")

    database_url: str = "postgresql+psycopg://govhub:govhub@localhost:5432/rulebook"
    # Migrations run as the database owner; the service runs as the app role (no
    # ownership, no row-level-security bypass). Empty: the runtime URL does both.
    migration_database_url: str = ""
    # Relative paths resolve against the working directory (/app in the container).
    due_dates_path: str = "data/config/due-dates.toml"
    # Crosswalks between frameworks (OSCAL 1.1.3 profiles with links; scripts/crosswalk.py).
    crosswalk_dir: str = "data/frameworks/crosswalks"
    # Approval-log checkpoints outside the database (empty disables).
    approval_checkpoint_file: str = "var/checkpoints/approval-log.jsonl"


@lru_cache
def get_settings() -> Settings:
    return Settings()
