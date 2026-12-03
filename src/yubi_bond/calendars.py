import calendar as _cal
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum


class BDC(str, Enum):
    UNADJUSTED = "unadjusted"
    FOLLOWING = "following"
    MODIFIED_FOLLOWING = "modified_following"
    PRECEDING = "preceding"


def is_eom(d: date) -> bool:
    return d.day == _cal.monthrange(d.year, d.month)[1]


def add_months(d: date, n: int, eom: bool = False) -> date:
    y, m = divmod(d.year * 12 + (d.month - 1) + n, 12)
    m += 1
    last = _cal.monthrange(y, m)[1]
    return date(y, m, last if eom else min(d.day, last))


@dataclass(frozen=True)
class Calendar:
    holidays: frozenset = frozenset()

    def is_business_day(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def _roll(self, d: date, step: int) -> date:
        while not self.is_business_day(d):
            d += timedelta(days=step)
        return d

    def adjust(self, d: date, bdc: BDC) -> date:
        if bdc is BDC.UNADJUSTED or self.is_business_day(d):
            return d
        if bdc is BDC.FOLLOWING:
            return self._roll(d, 1)
        if bdc is BDC.PRECEDING:
            return self._roll(d, -1)
        r = self._roll(d, 1)
        return r if r.month == d.month else self._roll(d, -1)
