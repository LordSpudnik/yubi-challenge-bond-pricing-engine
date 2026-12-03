import argparse
import json
import os
import sys
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np

from . import bench, fast
from .curve import ZeroCurve, price_from_curve, z_spread_from_clean
from .elasticity import estimate_demand_elasticity
from .instrument import Bond
from .pricing import dirty_from_yield, prepare, price_bond, yield_from_dirty
from .service import fmt_result, q
from .synthetic import random_bonds, random_settlement

DATA = Path(os.environ.get("YUBI_DATA", Path(__file__).resolve().parents[2] / "data" / "sample_bonds.json"))


def _row(cells, widths):
    return "  ".join(str(c).rjust(w) for c, w in zip(cells, widths))


def self_checks() -> list[tuple[str, bool]]:
    import random

    rng = random.Random(5)
    checks = []
    worst_rt = worst_par = Decimal(0)
    worst_fd = 0.0
    for b in random_bonds(150, seed=21):
        s = random_settlement(b, rng)
        pos = prepare(b, s)
        if not any(leg.t > 0 for leg in pos.legs):
            continue
        y = Decimal("0.0725")
        d = dirty_from_yield(pos, y)
        worst_rt = max(worst_rt, abs(yield_from_dirty(pos, d) - y))
        cmp_ = fast.compile_position(pos)
        bt = fast.pack([cmp_])
        worst_par = max(worst_par, abs(Decimal(float(fast.dirty_from_yield(bt, np.array([0.0725]))[0])) - d) / d)
        h = 1e-6
        p_up = float(dirty_from_yield(pos, y + Decimal(h)))
        p_dn = float(dirty_from_yield(pos, y - Decimal(h)))
        analytic = float(price_bond(b, s, ytm=y).dv01) * 1e4
        worst_fd = max(worst_fd, abs(-(p_up - p_dn) / (2 * h) - analytic) / analytic if analytic else 0)
    checks.append((f"yield round-trip max error {float(worst_rt):.2e} < 1e-20", worst_rt < Decimal("1e-20")))
    checks.append((f"decimal vs numpy dirty max rel error {float(worst_par):.2e} < 1e-12", worst_par < Decimal("1e-12")))
    checks.append((f"analytic vs finite-difference DV01 max rel error {worst_fd:.2e} < 1e-6", worst_fd < 1e-6))
    probe = Bond(coupon_rate="0.0725", frequency=2, dated_date="2024-02-29", maturity="2034-02-28", day_count="ACT/ACT ICMA")
    runs = {tuple(sorted(fmt_result(price_bond(probe, date(2026, 12, 3), ytm=Decimal("0.0711"))).items())) for _ in range(5)}
    par = price_bond(Bond(coupon_rate="0.07", frequency=2, dated_date="2026-01-15", maturity="2031-01-15", day_count="30/360 US", bdc="unadjusted"), date(2026, 7, 15), ytm=Decimal("0.07"))
    checks.append((f"par bond at coupon date: clean {q(par.clean, 10)} == 100", par.clean == Decimal(100) and par.accrued == 0))
    checks.append(("deterministic: 5 repeated runs give identical output", len(runs) == 1))
    return checks


def demo() -> int:
    cfg = json.loads(DATA.read_text())
    settle = date.fromisoformat(cfg["settlement"])
    print(f"Settlement {settle}  |  prices per 100 face\n")
    widths = [22, 11, 11, 10, 11, 8, 9, 9]
    print(_row(["bond", "clean", "dirty", "accrued", "ytm %", "mod dur", "convex", "dv01"], widths))
    for item in cfg["bonds"]:
        bond = Bond(**item["bond"])
        r = price_bond(bond, settle, ytm=Decimal(item["ytm"]) if "ytm" in item else None, clean_price=Decimal(item["clean_price"]) if "clean_price" in item else None)
        print(_row([item["id"], q(r.clean, 4), q(r.dirty, 4), q(r.accrued, 4), q(r.ytm * 100, 4), q(r.mod_duration, 3), q(r.convexity, 2), q(r.dv01, 4)], widths))

    curve = ZeroCurve(**cfg["curve"])
    print("\nCurve pricing (continuous zero curve, ACT/365F):")
    for item in cfg["bonds"][:3]:
        bond = Bond(**item["bond"])
        base = price_from_curve(bond, settle, curve)
        mkt = price_bond(bond, settle, ytm=Decimal(item["ytm"]) if "ytm" in item else None, clean_price=Decimal(item["clean_price"]) if "clean_price" in item else None)
        z = z_spread_from_clean(bond, settle, curve, mkt.clean)
        print(f"  {item['id']:<20} curve clean {q(base['clean'], 4):>10}   market clean {q(mkt.clean, 4):>10}   z-spread {q(z * 10000, 2):>8} bp")

    e = estimate_demand_elasticity(cfg["demand"]["prices"], cfg["demand"]["quantities"])
    print(f"\nDemand elasticity: {e['elasticity']:.3f} (95% CI {e['ci95'][0]:.3f} to {e['ci95'][1]:.3f}), R2 {e['r_squared']:.3f}, {e['regime']}")
    print(f"  1% price rise changes revenue by {e['revenue_change_pct_for_1pct_price_rise']:.3f}%")

    print("\nInvariant self-checks:")
    checks = self_checks()
    for msg, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {msg}")

    t0 = time.perf_counter()
    res = bench.run(n_batch=20000, n_single=500)
    print(
        f"\nQuick benchmark: decimal price p50 {res['decimal_engine']['price_from_yield_us_p50']:.0f} us, "
        f"numpy batch {res['numpy_engine']['price_per_sec']:.0f} prices/s, "
        f"{res['numpy_engine']['yield_solve_per_sec']:.0f} yield solves/s ({time.perf_counter() - t0:.1f}s)"
    )
    return 0 if all(ok for _, ok in checks) else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="yubi_bond")
    p.add_argument("command", choices=["demo", "bench", "serve"], nargs="?", default="demo")
    a = p.parse_args(argv)
    if a.command == "demo":
        return demo()
    if a.command == "bench":
        bench.main()
        return 0
    import uvicorn

    uvicorn.run("yubi_bond.api:app", host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8000")), log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
