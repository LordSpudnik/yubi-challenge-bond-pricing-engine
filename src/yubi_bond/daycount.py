import calendar
from datetime import date
from decimal import Decimal
from enum import Enum

from ._ctx import exact


class DayCount(str, Enum):
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    ACT_ACT_ICMA = "ACT/ACT ICMA"
    THIRTY_360_US = "30/360 US"
    THIRTY_E_360 = "30E/360"


def _last_feb(d: date) -> bool:
    return d.month == 2 and d.day == calendar.monthrange(d.year, 2)[1]


def _days_30_360_us(d1: date, d2: date) -> int:
    dd1, dd2 = d1.day, d2.day
    if _last_feb(d1) and _last_feb(d2):
        dd2 = 30
    if _last_feb(d1):
        dd1 = 30
    if dd2 == 31 and dd1 >= 30:
        dd2 = 30
    if dd1 == 31:
        dd1 = 30
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (dd2 - dd1)


def _days_30e_360(d1: date, d2: date) -> int:
    return (
        360 * (d2.year - d1.year)
        + 30 * (d2.month - d1.month)
        + (min(d2.day, 30) - min(d1.day, 30))
    )


def _days_in_year(y: int) -> int:
    return 366 if calendar.isleap(y) else 365


def _act_act_isda(d1: date, d2: date) -> Decimal:
    if d1.year == d2.year:
        return Decimal((d2 - d1).days) / Decimal(_days_in_year(d1.year))
    head = Decimal((date(d1.year + 1, 1, 1) - d1).days) / Decimal(_days_in_year(d1.year))
    tail = Decimal((d2 - date(d2.year, 1, 1)).days) / Decimal(_days_in_year(d2.year))
    return head + tail + Decimal(d2.year - d1.year - 1)


@exact
def year_fraction(
    dc: DayCount,
    d1: date,
    d2: date,
    ref_start: date | None = None,
    ref_end: date | None = None,
    freq: int = 0,
) -> Decimal:
    if d2 < d1:
        raise ValueError("end date precedes start date")
    if d1 == d2:
        return Decimal(0)
    if dc is DayCount.ACT_360:
        return Decimal((d2 - d1).days) / Decimal(360)
    if dc is DayCount.ACT_365F:
        return Decimal((d2 - d1).days) / Decimal(365)
    if dc is DayCount.THIRTY_360_US:
        return Decimal(_days_30_360_us(d1, d2)) / Decimal(360)
    if dc is DayCount.THIRTY_E_360:
        return Decimal(_days_30e_360(d1, d2)) / Decimal(360)
    if dc is DayCount.ACT_ACT_ISDA:
        return _act_act_isda(d1, d2)
    if dc is DayCount.ACT_ACT_ICMA:
        if ref_start is None or ref_end is None or freq <= 0:
            raise ValueError("ACT/ACT ICMA requires a reference period and frequency")
        return Decimal((d2 - d1).days) / (Decimal(freq) * Decimal((ref_end - ref_start).days))
    raise ValueError(f"unsupported day count {dc}")
