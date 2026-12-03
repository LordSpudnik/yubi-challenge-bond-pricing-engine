from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache

from ._ctx import exact
from .calendars import add_months, is_eom
from .daycount import year_fraction
from .instrument import Bond
from .schedule import generate_dates

FACE = Decimal(100)


@dataclass(frozen=True, slots=True)
class CashFlow:
    accrual_start: date
    accrual_end: date
    pay_date: date
    interest: Decimal
    principal: Decimal
    outstanding: Decimal
    regular: bool
    ref_start: date
    ref_end: date

    @property
    def total(self) -> Decimal:
        return self.interest + self.principal


@lru_cache(maxsize=8192)
@exact
def build_cashflows(bond: Bond) -> tuple[CashFlow, ...]:
    dates = generate_dates(bond.dated_date, bond.maturity, bond.frequency, bond.eom)
    cal = bond.calendar
    freq = bond.frequency
    snap = bond.eom and is_eom(bond.maturity)
    amort = {a.date: a.fraction for a in bond.amortization}
    outstanding = FACE
    out = []
    for i in range(1, len(dates)):
        s, e = dates[i - 1], dates[i]
        if freq:
            ref_start = add_months(e, -(12 // freq), snap)
            regular = ref_start == s
            rs, re = (s, e) if regular else (ref_start, e)
            yf = year_fraction(bond.day_count, s, e, rs, re, freq)
            interest = outstanding * bond.coupon_rate * yf
        else:
            regular, rs, re, interest = True, s, e, Decimal(0)
        last = i == len(dates) - 1
        principal = outstanding if last else amort.get(e, Decimal(0)) * FACE
        out.append(
            CashFlow(s, e, cal.adjust(e, bond.bdc), interest, principal, outstanding, regular, rs, re)
        )
        outstanding -= principal
    return tuple(out)
