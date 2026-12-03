from datetime import date
from decimal import Decimal

import pytest

from yubi_bond.calendars import BDC, Calendar, add_months
from yubi_bond.daycount import DayCount, year_fraction
from yubi_bond.schedule import generate_dates


def yf(dc, a, b, **kw):
    return year_fraction(dc, a, b, **kw)


def test_act_conventions():
    assert yf(DayCount.ACT_360, date(2026, 1, 1), date(2026, 7, 1)) == Decimal(181) / 360
    assert yf(DayCount.ACT_365F, date(2024, 1, 1), date(2025, 1, 1)) == Decimal(366) / 365


def test_30_360_us_february_rules():
    assert yf(DayCount.THIRTY_360_US, date(2025, 2, 28), date(2025, 8, 31)) == Decimal(1) / 2
    assert yf(DayCount.THIRTY_360_US, date(2024, 1, 31), date(2024, 3, 31)) == Decimal(60) / 360
    assert yf(DayCount.THIRTY_360_US, date(2024, 2, 29), date(2025, 2, 28)) == Decimal(1)


def test_30e_360():
    assert yf(DayCount.THIRTY_E_360, date(2025, 1, 31), date(2025, 3, 31)) == Decimal(60) / 360


def test_act_act_isda_across_leap_year():
    v = yf(DayCount.ACT_ACT_ISDA, date(2023, 7, 1), date(2024, 7, 1))
    assert v == Decimal(184) / 365 + Decimal(182) / 366


def test_act_act_icma_regular_period_is_one_over_freq():
    v = yf(DayCount.ACT_ACT_ICMA, date(2026, 1, 15), date(2026, 7, 15), ref_start=date(2026, 1, 15), ref_end=date(2026, 7, 15), freq=2)
    assert v == Decimal(1) / 2


def test_reverse_dates_rejected():
    with pytest.raises(ValueError):
        yf(DayCount.ACT_360, date(2026, 2, 1), date(2026, 1, 1))


def test_add_months_and_eom():
    assert add_months(date(2025, 1, 31), 1) == date(2025, 2, 28)
    assert add_months(date(2025, 2, 28), 6, eom=True) == date(2025, 8, 31)


def test_business_day_adjustments():
    cal = Calendar(frozenset({date(2026, 12, 31)}))
    assert cal.adjust(date(2026, 12, 31), BDC.FOLLOWING) == date(2027, 1, 1)
    assert cal.adjust(date(2026, 12, 31), BDC.MODIFIED_FOLLOWING) == date(2026, 12, 30)
    assert cal.adjust(date(2026, 12, 31), BDC.PRECEDING) == date(2026, 12, 30)
    assert cal.adjust(date(2026, 12, 31), BDC.UNADJUSTED) == date(2026, 12, 31)
    assert cal.adjust(date(2026, 12, 26), BDC.FOLLOWING) == date(2026, 12, 28)


def test_schedule_backward_with_short_first_stub():
    d = generate_dates(date(2026, 9, 20), date(2032, 5, 31), 2, True)
    assert d[0] == date(2026, 9, 20) and d[1] == date(2026, 11, 30) and d[-1] == date(2032, 5, 31)
    assert all(b > a for a, b in zip(d, d[1:]))


def test_schedule_regular_has_no_stub():
    d = generate_dates(date(2024, 1, 15), date(2027, 1, 15), 2, False)
    assert len(d) == 7
