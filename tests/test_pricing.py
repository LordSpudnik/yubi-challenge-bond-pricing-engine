import random
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from yubi_bond.cashflows import build_cashflows
from yubi_bond.instrument import Bond
from yubi_bond.pricing import dirty_from_yield, prepare, price_bond, yield_from_dirty
from yubi_bond.synthetic import random_bonds, random_settlement


def bond(**kw):
    base = dict(coupon_rate="0.07", frequency=2, dated_date="2026-01-15", maturity="2031-01-15", day_count="30/360 US", bdc="unadjusted")
    base.update(kw)
    return Bond(**base)


def test_par_at_coupon_date():
    r = price_bond(bond(), date(2026, 7, 15), ytm=Decimal("0.07"))
    assert r.clean == 100 and r.accrued == 0


def test_par_at_issue_date_all_frequencies():
    for f in (1, 2, 4, 12):
        b = bond(frequency=f, day_count="30/360 US")
        r = price_bond(b, date(2026, 1, 15), ytm=Decimal("0.07"))
        assert abs(r.dirty - 100) < Decimal("1e-30")


def test_premium_and_discount_ordering():
    b = bond()
    s = date(2026, 10, 1)
    assert price_bond(b, s, ytm=Decimal("0.05")).clean > 100 > price_bond(b, s, ytm=Decimal("0.09")).clean


def test_price_monotone_decreasing_in_yield():
    b = bond()
    pos = prepare(b, date(2026, 10, 1))
    ps = [dirty_from_yield(pos, Decimal(y) / 1000) for y in range(1, 200, 7)]
    assert all(a > c for a, c in zip(ps, ps[1:]))


def test_dirty_equals_clean_plus_accrued():
    r = price_bond(bond(), date(2026, 10, 1), ytm=Decimal("0.065"))
    assert r.clean + r.accrued == r.dirty and 0 < r.accrued < Decimal("3.5")


def test_accrued_30_360_exact():
    r = price_bond(bond(), date(2026, 10, 15), ytm=Decimal("0.07"))
    assert r.accrued == Decimal("1.75")


def test_zero_coupon_closed_form():
    b = Bond(coupon_rate="0", frequency=0, dated_date="2026-01-01", maturity="2031-01-01", day_count="ACT/365F", compounding=2)
    s = date(2026, 1, 1)
    r = price_bond(b, s, ytm=Decimal("0.08"))
    tau = Decimal((date(2031, 1, 1) - s).days) / 365
    expected = 100 * (Decimal("1.04")) ** (-2 * tau)
    assert abs(r.clean - expected) < Decimal("1e-30")
    assert r.accrued == 0


def test_last_period_uses_simple_yield():
    b = bond(maturity="2026-07-15", dated_date="2025-07-15")
    r = price_bond(b, date(2026, 5, 15), ytm=Decimal("0.07"))
    cf = 103.5
    expected = cf / (1 + 0.07 / 2 * (60 / 180))
    assert abs(float(r.dirty) - expected) < 1e-9


def test_amortization_principal_sums_to_face():
    b = bond(amortization=[{"date": "2028-07-15", "fraction": "0.3"}, {"date": "2029-07-15", "fraction": "0.2"}])
    cfs = build_cashflows(b)
    assert sum(c.principal for c in cfs) == 100
    assert cfs[-1].principal == 50 and all(x.outstanding >= y.outstanding for x, y in zip(cfs, cfs[1:]))


def test_coupon_paid_after_settlement_on_adjusted_date_is_in_dirty_not_clean():
    b2 = bond(bdc="following", dated_date="2025-11-29", maturity="2030-11-29", eom=False)
    cfs = build_cashflows(b2)
    sat = next(c for c in cfs if c.accrual_end.weekday() == 5)
    settle = sat.accrual_end
    pos = prepare(b2, settle)
    assert pos.legs[0].t == 0 and pos.accrued >= sat.interest
    r = price_bond(b2, settle, ytm=Decimal("0.07"))
    assert r.clean == r.dirty - r.accrued


def test_yield_roundtrip_fuzz():
    rng = random.Random(1)
    for b in random_bonds(120, seed=3):
        s = random_settlement(b, rng)
        pos = prepare(b, s)
        if not any(leg.t > 0 for leg in pos.legs):
            continue
        y = Decimal(str(round(rng.uniform(-0.01, 0.25), 6)))
        assert abs(yield_from_dirty(pos, dirty_from_yield(pos, y)) - y) < Decimal("1e-20")


def test_dv01_matches_finite_difference():
    b = bond(maturity="2036-01-15")
    s = date(2026, 10, 1)
    pos = prepare(b, s)
    y, h = Decimal("0.07"), Decimal("1e-6")
    fd = -(dirty_from_yield(pos, y + h) - dirty_from_yield(pos, y - h)) / (2 * h) * Decimal("0.0001")
    assert abs(price_bond(b, s, ytm=y).dv01 - fd) < Decimal("1e-8")


def test_convexity_positive_and_macaulay_between_zero_and_tenor():
    r = price_bond(bond(), date(2026, 10, 1), ytm=Decimal("0.07"))
    assert r.convexity > 0 and 0 < r.macaulay_duration < 5


def test_deterministic_identical_output():
    outs = {str(price_bond(bond(), date(2026, 10, 1), ytm=Decimal("0.0711"))) for _ in range(10)}
    assert len(outs) == 1


@pytest.mark.parametrize(
    "kw",
    [
        dict(maturity="2025-12-31"),
        dict(frequency=3),
        dict(coupon_rate="-0.01"),
        dict(coupon_rate="NaN"),
        dict(coupon_rate="abc"),
        dict(frequency=0),
        dict(day_count="BUS/252"),
        dict(amortization=[{"date": "2028-07-16", "fraction": "0.3"}]),
        dict(amortization=[{"date": "2028-07-15", "fraction": "0.6"}, {"date": "2029-07-15", "fraction": "0.5"}]),
        dict(unknown_field=1),
    ],
)
def test_invalid_bonds_rejected(kw):
    with pytest.raises(ValidationError):
        bond(**kw)


def test_settlement_edges_rejected():
    b = bond()
    with pytest.raises(ValueError):
        price_bond(b, date(2031, 1, 15), ytm=Decimal("0.07"))
    with pytest.raises(ValueError):
        price_bond(b, date(2025, 12, 1), ytm=Decimal("0.07"))
    with pytest.raises(ValueError):
        price_bond(b, date(2026, 10, 1))
    with pytest.raises(ValueError):
        price_bond(b, date(2026, 10, 1), ytm=Decimal("0.07"), clean_price=Decimal("100"))


def test_unsolvable_prices_rejected():
    pos = prepare(bond(), date(2026, 10, 1))
    with pytest.raises(ValueError):
        yield_from_dirty(pos, Decimal(0))
    with pytest.raises(ValueError):
        yield_from_dirty(pos, Decimal("1e9"))


def test_negative_yield_supported():
    r = price_bond(bond(), date(2026, 10, 1), ytm=Decimal("-0.01"))
    assert r.clean > 100
    assert abs(price_bond(bond(), date(2026, 10, 1), clean_price=r.clean).ytm - Decimal("-0.01")) < Decimal("1e-20")


def test_concurrent_calls_are_identical():
    b = bond()
    s = date(2026, 10, 1)

    def run(_):
        return str(price_bond(b, s, ytm=Decimal("0.0711")))

    with ThreadPoolExecutor(8) as ex:
        assert len(set(ex.map(run, range(200)))) == 1
