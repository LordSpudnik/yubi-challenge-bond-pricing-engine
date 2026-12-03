from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ._ctx import exact
from .cashflows import build_cashflows
from .instrument import Bond, Dec
from .pricing import prepare

ZERO = Decimal(0)


class CurvePoint(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    years: Dec = Field(gt=0, le=100)
    rate: Dec = Field(gt=Decimal("-0.1"), lt=1)


class ZeroCurve(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    points: tuple[CurvePoint, ...] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _sorted(self):
        ys = [p.years for p in self.points]
        if any(b <= a for a, b in zip(ys, ys[1:])):
            raise ValueError("curve pillars must be strictly increasing")
        return self

    def rate(self, t: Decimal) -> Decimal:
        pts = self.points
        if t <= pts[0].years:
            return pts[0].rate
        if t >= pts[-1].years:
            return pts[-1].rate
        for a, b in zip(pts, pts[1:]):
            if t <= b.years:
                w = (t - a.years) / (b.years - a.years)
                return a.rate + w * (b.rate - a.rate)
        raise AssertionError("unreachable")


def _pv(bond: Bond, settle: date, curve: ZeroCurve, spread: Decimal) -> Decimal:
    total = ZERO
    for c in build_cashflows(bond):
        if c.pay_date > settle:
            t = Decimal((c.pay_date - settle).days) / Decimal(365)
            total += c.total * (-(curve.rate(t) + spread) * t).exp()
    return total


@exact
def price_from_curve(bond: Bond, settle: date, curve: ZeroCurve, z_spread: Decimal = ZERO):
    pos = prepare(bond, settle)
    dirty = _pv(bond, settle, curve, z_spread)
    return {"dirty": dirty, "accrued": pos.accrued, "clean": dirty - pos.accrued}


@exact
def z_spread_from_clean(bond: Bond, settle: date, curve: ZeroCurve, clean: Decimal) -> Decimal:
    target = clean + prepare(bond, settle).accrued
    if target <= 0:
        raise ValueError("price must be positive")
    lo, hi = Decimal("-0.5"), Decimal(5)
    if not (_pv(bond, settle, curve, hi) <= target <= _pv(bond, settle, curve, lo)):
        raise ValueError("price outside solvable spread range")
    for _ in range(200):
        mid = (lo + hi) / 2
        if _pv(bond, settle, curve, mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo < Decimal("1e-24"):
            break
    return (lo + hi) / 2
