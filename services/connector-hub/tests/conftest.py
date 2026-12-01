"""connector-hub test setup: trust the test keys; test clients act as one person with
every role in the fictional tenants unless a test sends its own caller. Notification tests
get their own PostgreSQL test database (``CONNECTOR_HUB_TEST_DATABASE_URL``)."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from connector_hub.app import app
from connector_hub.db import get_session
from connector_hub.migrate import downgrade, ensure_database, upgrade
from govhub_shared.auth.testing import KEYS
from govhub_shared.auth.web import install

install(app, "connector-hub", KEYS.trust)

DEFAULT_URL = "postgresql+psycopg://govhub:govhub@localhost:5432/connector_hub_test"
# Every table, emptied before each test (append-only triggers switched off as the owner).
TABLES = ("notification_attempts", "notification_deliveries", "notifications",
          "notification_subscriptions", "access_log")  # fmt: skip


@pytest.fixture(scope="session")
def ch_database_url() -> str:
    url = os.environ.get("CONNECTOR_HUB_TEST_DATABASE_URL", DEFAULT_URL)
    try:
        ensure_database(url)
    except OperationalError as exc:
        pytest.exit(f"PostgreSQL not reachable for connector-hub tests: {exc}", returncode=1)
    downgrade(url)
    upgrade(url)
    return url


@pytest.fixture(scope="session")
def ch_engine(ch_database_url: str) -> Iterator[Engine]:
    engine = create_engine(ch_database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def ch_db(ch_engine: Engine) -> Iterator[Session]:
    with ch_engine.begin() as conn:
        for table in TABLES:
            conn.execute(text(f"ALTER TABLE {table} DISABLE TRIGGER USER"))
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
        for table in TABLES:
            conn.execute(text(f"ALTER TABLE {table} ENABLE TRIGGER USER"))
    factory = sessionmaker(bind=ch_engine, expire_on_commit=False)

    def _session() -> Iterator[Session]:
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = _session
    with factory() as session:
        yield session
    app.dependency_overrides.pop(get_session, None)
