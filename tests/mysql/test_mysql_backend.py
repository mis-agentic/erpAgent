"""Behaviour that only real MySQL has: grants, snapshots, DECIMAL, collation and CHAR(36) UUIDs."""

from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, Table, false, insert, select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

from erp_agent.api.main import create_app
from erp_agent.config import Settings
from erp_agent.database.dataset_tables import quarantine, raw_tables
from erp_agent.database.engine import database_engine
from erp_agent.database.tables import ExactMoney, ar, entities, runs

pytestmark = pytest.mark.mysql

DENIED = {1142, 1143, 1792}  # table/column access denied, write in read-only transaction


def _denied(conn: Connection, statement) -> None:
    with pytest.raises(DBAPIError) as caught:
        conn.execute(statement)
    assert caught.value.orig.args[0] in DENIED
    conn.rollback()


def test_reader_and_writer_privileges(mysql_settings: Settings) -> None:
    reader = database_engine(mysql_settings.read_url, read=True)
    writer = database_engine(mysql_settings.database_url)
    try:
        with reader.connect() as read, writer.connect() as write:
            assert read.scalar(select(ar.c.id).limit(1))
            _denied(read, select(raw_tables["customers"].c.id).limit(1))
            _denied(read, select(runs.c.run_id).limit(1))
            _denied(read, update(ar).where(false()).values(status="VOID"))
            assert write.execute(select(runs.c.run_id).limit(1)).all() is not None
            _denied(write, select(ar.c.id).limit(1))
            _denied(write, update(ar).where(false()).values(status="VOID"))
    finally:
        reader.dispose()
        writer.dispose()


def test_reader_session_is_read_only_snapshot_in_utc(mysql_settings: Settings) -> None:
    reader = database_engine(mysql_settings.read_url, read=True)
    try:
        with reader.connect() as read:
            row = read.exec_driver_sql(
                "SELECT VERSION(), @@transaction_isolation, @@transaction_read_only, "
                "@@session.time_zone"
            ).one()
    finally:
        reader.dispose()
    assert row[0].startswith("8.4.")
    assert tuple(row[1:]) == ("REPEATABLE-READ", 1, "+00:00")


def test_exact_money_round_trip_on_mysql(mysql_settings: Settings) -> None:
    assert mysql_settings.erp_admin_database_url
    admin = database_engine(mysql_settings.erp_admin_database_url)
    probe = Table(
        "pt_money_probe",
        MetaData(),
        Column("id", Integer, primary_key=True, autoincrement=False),
        Column("amount", ExactMoney),
    )
    amounts = [Decimal("9999999999999999.9999"), Decimal("0.0001"), Decimal("-123.4500")]
    try:
        with admin.begin() as conn:
            probe.create(conn)
            conn.execute(
                insert(probe), [{"id": i, "amount": a} for i, a in enumerate(amounts, start=1)]
            )
            stored = conn.scalars(select(probe.c.amount).order_by(probe.c.id)).all()
            probe.drop(conn)
    finally:
        admin.dispose()
    assert stored == amounts
    assert all(isinstance(value, Decimal) for value in stored)


def test_import_quarantines_values_beyond_decimal_precision(mysql_settings: Settings) -> None:
    importer = database_engine(mysql_settings.import_url)
    try:
        with importer.connect() as conn:
            assert conn.scalar(select(quarantine.c.id).limit(1)) is not None
            count = conn.exec_driver_sql(f"SELECT COUNT(*) FROM {quarantine.name}").scalar_one()
    finally:
        importer.dispose()
    assert count == 638


def test_entity_codes_are_case_sensitive(mysql_settings: Settings) -> None:
    reader = database_engine(mysql_settings.read_url, read=True)
    try:
        with reader.connect() as read:

            def count(code: str) -> int:
                query = select(entities.c.id).where(entities.c.entity_code == code)
                return len(read.execute(query).all())

            assert count("TW01") >= 1
            assert count("tw01") == 0
    finally:
        reader.dispose()


@pytest.mark.parametrize(
    ("scenario", "ar_open", "ap_open", "net"),
    [
        ("fixture_only", "1200000.0000", "800000.0000", "400000.0000"),
        ("baseline", "195952.3200", "196909.7350", "-957.4150"),
    ],
)
def test_analyze_persists_report_on_mysql(
    mysql_settings: Settings, scenario: str, ar_open: str, ap_open: str, net: str
) -> None:
    body = {
        "entity_ids": ["TW01"],
        "as_of_date": "2026-11-27",
        "horizon_months": 6,
        "currencies": ["USD"],
        "include_overdue_summary": True,
        "scenario": scenario,
    }
    headers = {"X-API-Key": "pt-a", "Idempotency-Key": f"pt-{uuid4()}"}
    with TestClient(create_app(mysql_settings)) as client:
        response = client.post("/v1/exposures/analyze", json=body, headers=headers)
        assert response.status_code == 200, response.text
        report = response.json()
        jan = next(item for item in report["exposures"] if item["period"] == "2027-01")
        assert (jan["ar_open"], jan["ap_open"], jan["net_exposure"]) == (ar_open, ap_open, net)
        path = f"/v1/exposures/{report['run_id']}"
        assert client.get(path, headers={"X-API-Key": "pt-b"}).status_code == 404
        assert client.get(path, headers={"X-API-Key": "pt-a"}).json() == report

    writer = database_engine(mysql_settings.database_url)
    try:
        with writer.connect() as conn:
            stored = conn.scalar(select(runs.c.run_id).where(runs.c.run_id == report["run_id"]))
    finally:
        writer.dispose()
    assert stored == UUID(report["run_id"])
