"""A throwaway MySQL database for tests that need real MySQL behaviour.

Uses the Compose MySQL by default: the admin URL comes from MYSQL_TEST_ADMIN_URL or, failing
that, ERP_ADMIN_DATABASE_URL in .env. Tests skip when MySQL or the pinned source is unavailable.
Everything lives in its own database (erp_pytest) and its own accounts, all dropped afterwards.
"""

import os
from collections.abc import Iterator
from secrets import token_hex

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import OperationalError

from erp_agent.config import Settings
from erp_agent.database.engine import database_engine
from erp_agent.ingestion.load_mysql import import_source
from erp_agent.ingestion.mapping import MAPPING_PATH, read_mapping
from erp_agent.ingestion.profile import profile
from erp_agent.ingestion.scenario_builder import build_scenarios, read_scenario, register_fixture
from erp_agent.ingestion.source_manifest import SOURCE_PATH
from erp_agent.ingestion.source_reader import load_source
from scripts.provision_mysql_roles import provision_mysql
from scripts.seed_demo import seed

DATABASE = "erp_pytest"
ROLES = {"reader": "erp_pt_read", "writer": "erp_pt_app", "importer": "erp_pt_import"}
API_KEYS = (
    '{"pt-a":{"tenant_id":"DEMO_A","actor_id":"pt-a","entity_ids":["TW01"],"dataset_admin":true},'
    '"pt-b":{"tenant_id":"DEMO_B","actor_id":"pt-b","entity_ids":["TW01"]}}'
)


def _admin_server_url() -> URL | None:
    raw = os.environ.get("MYSQL_TEST_ADMIN_URL") or Settings().erp_admin_database_url
    if not raw or make_url(raw).get_backend_name() != "mysql":
        return None
    return make_url(raw).set(database=None)


def _render(url: URL) -> str:
    return url.render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def mysql_settings() -> Iterator[Settings]:
    server = _admin_server_url()
    if server is None:
        pytest.skip("No MySQL admin URL (set MYSQL_TEST_ADMIN_URL or ERP_ADMIN_DATABASE_URL)")
    if not SOURCE_PATH.is_file():
        pytest.skip("Pinned Microsoft source is not available")
    bootstrap = create_engine(_render(server), connect_args={"connect_timeout": 3})
    try:
        with bootstrap.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
    except OperationalError:
        bootstrap.dispose()
        pytest.skip("MySQL is not reachable; start it with `docker compose up -d db`")

    def drop_all() -> None:
        with bootstrap.begin() as conn:
            conn.exec_driver_sql(f"DROP DATABASE IF EXISTS `{DATABASE}`")
            for user in ROLES.values():
                conn.exec_driver_sql("DROP USER IF EXISTS %s@%s", (user, "%"))

    drop_all()
    with bootstrap.begin() as conn:
        conn.exec_driver_sql(
            f"CREATE DATABASE `{DATABASE}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_as_cs"
        )
    admin = server.set(database=DATABASE, query={"charset": "utf8mb4"})
    urls = {
        role: _render(admin.set(username=user, password=token_hex(16)))
        for role, user in ROLES.items()
    }
    settings = Settings(
        _env_file=None,
        app_env="development",
        database_url=urls["writer"],
        erp_read_database_url=urls["reader"],
        erp_import_database_url=urls["importer"],
        erp_admin_database_url=_render(admin),
        demo_api_keys_json=API_KEYS,
        mcp_internal_token="pt-service",
        session_database=":memory:",
    )
    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setenv("DATABASE_URL", _render(admin))
            mp.setenv("ERP_ADMIN_DATABASE_URL", _render(admin))
            command.upgrade(Config("alembic.ini"), "head")
        provision_mysql(settings)
        importer = database_engine(settings.import_url)
        try:
            identity, sheets = load_source(SOURCE_PATH)
            manifest, _ = profile(identity, sheets)
            import_source(importer, manifest, sheets, read_mapping(MAPPING_PATH))
            build_scenarios(importer, read_scenario())
            seed(importer, finance=True)
            register_fixture(importer)
        finally:
            importer.dispose()
        yield settings
    finally:
        drop_all()
        bootstrap.dispose()
