"""Misconfigured database URLs must stop the service instead of running with the wrong role."""

import pytest

from erp_agent.config import Settings
from scripts.provision_mysql_roles import provision_mysql

DB = "127.0.0.1:3307/erp_demo"
READ = f"mysql+pymysql://erp_read:r@{DB}"
APP = f"mysql+pymysql://erp_app:a@{DB}"
IMPORT = f"mysql+pymysql://erp_importer:i@{DB}"
ADMIN = f"mysql+pymysql://root:x@{DB}"


def make(**values: str | None) -> Settings:
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def test_distinct_reader_and_writer_in_same_database_is_accepted() -> None:
    settings = make(database_url=APP, erp_read_database_url=READ, erp_import_database_url=IMPORT)
    assert settings.read_url == READ
    assert settings.import_url == IMPORT


@pytest.mark.parametrize(
    "reader",
    [
        pytest.param(f"mysql+pymysql://erp_app:a@{DB}", id="same-account-as-writer"),
        pytest.param("mysql+pymysql://erp_read:r@127.0.0.1:3307/other_db", id="other-database"),
        pytest.param("sqlite:///erp.db", id="other-database-type"),
    ],
)
def test_reader_misconfiguration_is_rejected(reader: str) -> None:
    with pytest.raises(ValueError, match="distinct roles in the same database"):
        _ = make(database_url=APP, erp_read_database_url=reader).read_url


def test_server_database_requires_explicit_reader_and_importer() -> None:
    settings = make(database_url=APP)
    with pytest.raises(ValueError, match="ERP_READ_DATABASE_URL is required"):
        _ = settings.read_url
    with pytest.raises(ValueError, match="ERP_IMPORT_DATABASE_URL is required"):
        _ = settings.import_url


def test_sqlite_test_database_may_share_one_url() -> None:
    settings = make(database_url="sqlite:///erp.db")
    assert settings.read_url == settings.import_url == "sqlite:///erp.db"


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"erp_admin_database_url": None}, id="missing-admin"),
        pytest.param({"erp_import_database_url": READ.replace("erp_read", "erp_app")}, id="reused"),
        pytest.param(
            {"erp_import_database_url": IMPORT.replace("erp_demo", "other_db")}, id="other-db"
        ),
    ],
)
def test_mysql_provisioning_rejects_bad_roles_before_connecting(overrides: dict) -> None:
    values = {
        "database_url": APP,
        "erp_read_database_url": READ,
        "erp_import_database_url": IMPORT,
        "erp_admin_database_url": ADMIN,
        **overrides,
    }
    with pytest.raises(ValueError):
        provision_mysql(make(**values))
