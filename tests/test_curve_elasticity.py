import math
from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from yubi_bond.curve import ZeroCurve, price_from_curve, z_spread_from_clean
from yubi_bond.elasticity import estimate_demand_elasticity
from yubi_bond.instrument import Bond
from yubi_bond.cashflows import build_cashflows


def flat(rate):
    return ZeroCurve(points=[{"years": "1", "rate": rate}, {"years": "30", "rate": rate}])


B = Bond(coupon_rate="0.07", frequency=2, dated_date="2026-01-15", maturity="2031-01-15", day_count="30/360 US")
S = date(2026, 10, 1)


def test_flat_curve_matches_manual_discounting():
    res = price_from_curve(B, S, flat("0.06"))
    manual = sum(float(c.total) * math.exp(-0.06 * (c.pay_date - S).days / 365) for c in build_cashflows(B) if c.pay_date > S)
    assert abs(float(res["dirty"]) - manual) < 1e-9


def test_price_decreases_with_spread_and_roundtrips():
    p0 = price_from_curve(B, S, flat("0.06"), Decimal("0.00"))["clean"]
    p1 = price_from_curve(B, S, flat("0.06"), Decimal("0.01"))["clean"]
    assert p1 < p0
    assert abs(z_spread_from_clean(B, S, flat("0.06"), p1) - Decimal("0.01")) < Decimal("1e-18")


def test_curve_interpolation_and_extrapolation():
    c = ZeroCurve(points=[{"years": "1", "rate": "0.05"}, {"years": "3", "rate": "0.07"}])
    assert c.rate(Decimal("0.2")) == Decimal("0.05")
    assert c.rate(Decimal("2")) == Decimal("0.06")
    assert c.rate(Decimal("50")) == Decimal("0.07")


def test_curve_validation():
    with pytest.raises(ValueError):
        ZeroCurve(points=[{"years": "2", "rate": "0.05"}, {"years": "1", "rate": "0.06"}])
    with pytest.raises(ValueError):
        ZeroCurve(points=[])


def test_elasticity_recovers_true_value_without_noise():
    p = np.linspace(95, 105, 30)
    r = estimate_demand_elasticity(p, 1000 * p ** -1.5)
    assert abs(r["elasticity"] - 1.5) < 1e-9 and r["regime"] == "elastic" and r["r_squared"] > 0.999999


def test_elasticity_ci_coverage_with_noise():
    hits = 0
    for seed in range(40):
        rng = np.random.default_rng(seed)
        p = rng.uniform(80, 120, 150)
        q = 1000 * p ** -0.6 * np.exp(rng.normal(0, 0.1, 150))
        lo, hi = estimate_demand_elasticity(p, q, n_boot=300)["ci95"]
        hits += lo <= 0.6 <= hi
    assert hits >= 34


def test_elasticity_is_deterministic():
    p = np.linspace(95, 105, 20)
    q = 500 * p ** -1.1 * (1 + 0.01 * np.sin(np.arange(20)))
    assert estimate_demand_elasticity(p, q) == estimate_demand_elasticity(p, q)


@pytest.mark.parametrize(
    "p,q",
    [([1, 2, 3], [1, 2, 3]), ([1, 1, 1, 1], [1, 2, 3, 4]), ([1, 2, 3, -4], [1, 2, 3, 4]), ([1, 2, 3, 4], [1, 2, 0, 4]), ([1, 2, 3, float("nan")], [1, 2, 3, 4]), ([1, 2, 3, 4], [1, 2, 3])],
)
def test_elasticity_rejects_bad_input(p, q):
    with pytest.raises(ValueError):
        estimate_demand_elasticity(p, q)
