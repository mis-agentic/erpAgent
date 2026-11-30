"""Month windows and where a due date lands: overdue, a monthly bucket, or beyond the horizon."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from erp_agent.contracts.requests import ExposureRequest
from erp_agent.database.repository import Snapshot
from erp_agent.domain.date_buckets import month_window
from erp_agent.domain.exposure_calculator import calculate
from erp_agent.domain.validation import validate_exposure
from tests.unit.test_exposure_calculator import AR, ENTITIES


@pytest.mark.parametrize(
    ("as_of", "months", "expected"),
    [
        (date(2026, 12, 15), 3, (date(2026, 12, 1), date(2027, 3, 1))),
        (date(2026, 12, 31), 6, (date(2026, 12, 1), date(2027, 6, 1))),
        (date(2027, 1, 31), 6, (date(2027, 1, 1), date(2027, 7, 1))),
        (date(2027, 1, 1), 3, (date(2027, 1, 1), date(2027, 4, 1))),
        (date(2028, 2, 29), 3, (date(2028, 2, 1), date(2028, 5, 1))),
        (date(2027, 10, 31), 3, (date(2027, 10, 1), date(2028, 1, 1))),
    ],
)
def test_month_window(as_of: date, months: int, expected: tuple[date, date]) -> None:
    assert month_window(as_of, months) == expected


def _place(as_of: date, due: date, horizon: int = 3) -> tuple[list[str], Decimal]:
    """Return the exposure periods and overdue AR for one open USD receivable."""
    request = ExposureRequest(entity_ids=["TW01"], as_of_date=as_of, horizon_months=horizon)
    snapshot = Snapshot(ENTITIES, (replace(AR, due_date=due),), ())
    report = calculate(snapshot, request)
    validate_exposure(report, snapshot, request)
    overdue = sum((row.overdue_ar for row in report.overdue_summary), Decimal(0))
    return [item.period for item in report.exposures], overdue


AS_OF = date(2026, 11, 27)  # horizon 3 -> window ends 2027-02-01 (exclusive)


@pytest.mark.parametrize(
    ("due", "periods", "overdue"),
    [
        (date(2026, 11, 1), [], AR.original_amount),  # earlier this month: overdue
        (date(2026, 11, 26), [], AR.original_amount),  # one day before as_of: overdue
        (date(2026, 11, 27), ["2026-11"], Decimal(0)),  # due on as_of: still current
        (date(2026, 11, 30), ["2026-11"], Decimal(0)),
        (date(2026, 12, 31), ["2026-12"], Decimal(0)),  # crosses the year boundary next
        (date(2027, 1, 1), ["2027-01"], Decimal(0)),
        (date(2027, 1, 31), ["2027-01"], Decimal(0)),  # last day inside the horizon
        (date(2027, 2, 1), [], Decimal(0)),  # first day past the horizon: excluded
    ],
)
def test_due_date_boundaries(due: date, periods: list[str], overdue: Decimal) -> None:
    assert _place(AS_OF, due) == (periods, overdue)


def test_horizon_six_months_includes_month_five() -> None:
    assert _place(AS_OF, date(2027, 4, 30), horizon=6) == (["2027-04"], Decimal(0))
    assert _place(AS_OF, date(2027, 5, 1), horizon=6) == ([], Decimal(0))


def test_leap_day_due_date() -> None:
    assert _place(date(2028, 2, 28), date(2028, 2, 29)) == (["2028-02"], Decimal(0))
    assert _place(date(2028, 3, 1), date(2028, 2, 29)) == ([], AR.original_amount)


def test_month_end_as_of_date() -> None:
    assert _place(date(2027, 1, 31), date(2027, 1, 31)) == (["2027-01"], Decimal(0))
    # Horizon 3 from 2027-01-31 covers Jan, Feb and Mar; February ends on the 28th.
    assert _place(date(2027, 1, 31), date(2027, 2, 28)) == (["2027-02"], Decimal(0))
    assert _place(date(2027, 1, 31), date(2027, 3, 31)) == (["2027-03"], Decimal(0))
    assert _place(date(2027, 1, 31), date(2027, 4, 1)) == ([], Decimal(0))
