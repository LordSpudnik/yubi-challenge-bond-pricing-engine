from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from ._ctx import exact
from .cashflows import build_cashflows
from .daycount import year_fraction
from .instrument import Bond

ZERO = Decimal(0)
ONE = Decimal(1)
BP = Decimal("0.0001")


@dataclass(frozen=True, slots=True)
class Leg:
    t: Decimal
    amount: Decimal


@dataclass(frozen=True, slots=True)
class Position:
    legs: tuple[Leg, ...]
    freq: int
    simple: bool
    accrued: Decimal


@dataclass(frozen=True, slots=True)
class PriceResult:
    ytm: Decimal
    clean: Decimal
    dirty: Decimal
    accrued: Decimal
    mod_duration: Decimal
    macaulay_duration: Decimal
    convexity: Decimal
    dv01: Decimal
    yield_elasticity: Decimal
    market_value: Decimal


@exact
def prepare(bond: Bond, settle: date) -> Position:
    if settle < bond.dated_date:
        raise ValueError("settlement before dated_date")
    cfs = build_cashflows(bond)
    rem = [c for c in cfs if c.pay_date > settle]
    if not rem:
        raise ValueError("settlement on or after final payment")
    f = bond.y_freq
    dc = bond.day_count
    if bond.frequency == 0:
        c = rem[0]
        t = f * year_fraction(dc, settle, c.accrual_end) if c.accrual_end > settle else ZERO
        return Position((Leg(t, c.principal),), f, False, ZERO)

    accrued = ZERO
    for c in cfs:
        if c.accrual_start <= settle < c.accrual_end:
            if c.pay_date > settle:
                accrued += c.outstanding * bond.coupon_rate * year_fraction(
                    dc, c.accrual_start, settle, c.ref_start, c.ref_end, bond.frequency
                )
            break

    legs = []
    t = None
    for c in rem:
        if c.accrual_end <= settle:
            accrued += c.interest
            legs.append(Leg(ZERO, c.total))
            continue
        if t is None:
            if c.regular and c.accrual_start <= settle:
                w = year_fraction(dc, settle, c.accrual_end, c.ref_start, c.ref_end, bond.frequency) / year_fraction(
                    dc, c.accrual_start, c.accrual_end, c.ref_start, c.ref_end, bond.frequency
                )
            else:
                w = f * year_fraction(dc, settle, c.accrual_end, c.ref_start, c.ref_end, bond.frequency)
            t = w
        else:
            t += ONE
        legs.append(Leg(t, c.total))
    simple = sum(1 for leg in legs if leg.t > 0) == 1
    return Position(tuple(legs), f, simple, accrued)


def _terms(pos: Position, y: Decimal):
    f = Decimal(pos.freq)
    base = ONE + y / f
    return f, base


def _sums(pos: Position, y: Decimal, order: int):
    f, base = _terms(pos, y)
    p = d1 = d2 = ZERO
    for leg in pos.legs:
        t, a = leg.t, leg.amount
        if t == 0:
            p += a
            continue
        if pos.simple:
            df = ONE / (ONE + y / f * t)
            p += a * df
            if order:
                d1 -= a * (t / f) * df * df
            if order > 1:
                d2 += 2 * a * (t / f) ** 2 * df**3
        else:
            df = base ** (-t)
            p += a * df
            if order:
                d1 -= a * (t / f) * df / base
            if order > 1:
                d2 += a * t * (t + ONE) / (f * f) * df / (base * base)
    return p, d1, d2


@exact
def dirty_from_yield(pos: Position, y: Decimal) -> Decimal:
    if ONE + y / Decimal(pos.freq) <= 0:
        raise ValueError("yield below -frequency")
    return _sums(pos, y, 0)[0]


@exact
def yield_from_dirty(pos: Position, target: Decimal) -> Decimal:
    if target <= 0:
        raise ValueError("price must be positive")
    if all(leg.t == 0 for leg in pos.legs):
        raise ValueError("yield undefined: all cash flows due at settlement")
    f = Decimal(pos.freq)
    lo, hi = -f / 2, Decimal(50)
    if not (_sums(pos, hi, 0)[0] <= target <= _sums(pos, lo, 0)[0]):
        raise ValueError("price outside solvable yield range")
    y = Decimal("0.05")
    tol = Decimal("1e-28")
    for _ in range(300):
        p, d1, _ = _sums(pos, y, 1)
        err = p - target
        if err == 0:
            return y
        if err > 0:
            lo = y
        else:
            hi = y
        ny = y - err / d1 if d1 != 0 else None
        if ny is None or not (lo < ny < hi):
            ny = (lo + hi) / 2
        if abs(ny - y) < tol:
            return ny
        y = ny
    raise ArithmeticError("yield solver failed to converge")


@exact
def risk(pos: Position, y: Decimal):
    p, d1, d2 = _sums(pos, y, 2)
    f, base = _terms(pos, y)
    mac = ZERO
    for leg in pos.legs:
        if leg.t:
            df = ONE / (ONE + y / f * leg.t) if pos.simple else base ** (-leg.t)
            mac += leg.t / f * leg.amount * df
    return {
        "mod_duration": -d1 / p,
        "macaulay_duration": mac / p,
        "convexity": d2 / p,
        "dv01": -d1 * BP,
    }


@exact
def price_bond(
    bond: Bond,
    settle: date,
    *,
    ytm: Decimal | None = None,
    clean_price: Decimal | None = None,
) -> PriceResult:
    if (ytm is None) == (clean_price is None):
        raise ValueError("provide exactly one of ytm or clean_price")
    pos = prepare(bond, settle)
    if ytm is None:
        ytm = yield_from_dirty(pos, clean_price + pos.accrued)
        dirty = clean_price + pos.accrued
    else:
        dirty = dirty_from_yield(pos, ytm)
    r = risk(pos, ytm)
    return PriceResult(
        ytm=ytm,
        clean=dirty - pos.accrued,
        dirty=dirty,
        accrued=pos.accrued,
        mod_duration=r["mod_duration"],
        macaulay_duration=r["macaulay_duration"],
        convexity=r["convexity"],
        dv01=r["dv01"],
        yield_elasticity=-r["mod_duration"] * ytm,
        market_value=dirty / 100 * bond.notional,
    )
