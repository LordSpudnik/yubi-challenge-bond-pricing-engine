import random
from datetime import date, timedelta

from .calendars import add_months
from .daycount import DayCount
from .instrument import Amortization, Bond
from .schedule import generate_dates

_DC = list(DayCount)
_BDC = ["following", "modified_following", "preceding", "unadjusted"]


def random_bonds(n: int, seed: int = 11, allow_zero: bool = True, allow_amort: bool = True):
    rng = random.Random(seed)
    out = []
    anchor = date(2026, 12, 1)
    while len(out) < n:
        freq = rng.choice([0, 1, 2, 2, 4, 12]) if allow_zero else rng.choice([1, 2, 4, 12])
        dc = rng.choice(_DC)
        if freq == 0 and dc is DayCount.ACT_ACT_ICMA:
            dc = DayCount.ACT_365F
        dated = anchor - timedelta(days=rng.randint(0, 3000))
        maturity = anchor + timedelta(days=rng.randint(200, 9000))
        holidays = tuple(anchor + timedelta(days=rng.randint(-3000, 9000)) for _ in range(rng.randint(0, 40)))
        amort = ()
        if allow_amort and freq and rng.random() < 0.15:
            mids = generate_dates(dated, maturity, freq, True)[1:-1]
            if len(mids) >= 3:
                picks = sorted(rng.sample(mids, 2))
                amort = tuple(Amortization(date=d, fraction="0.2") for d in picks)
        try:
            out.append(
                Bond(
                    coupon_rate="0" if freq == 0 else str(round(rng.uniform(0.0, 0.14), 5)),
                    frequency=freq,
                    dated_date=dated,
                    maturity=maturity,
                    day_count=dc,
                    bdc=rng.choice(_BDC),
                    eom=rng.random() < 0.5,
                    holidays=holidays,
                    amortization=amort,
                )
            )
        except ValueError:
            continue
    return out


def random_settlement(bond: Bond, rng: random.Random) -> date:
    span = (bond.maturity - bond.dated_date).days
    for _ in range(50):
        d = bond.dated_date + timedelta(days=rng.randint(0, max(span - 10, 0)))
        if d >= date(2000, 1, 1):
            return d
    return bond.dated_date


__all__ = ["random_bonds", "random_settlement", "add_months"]
