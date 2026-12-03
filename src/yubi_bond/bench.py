import json
import platform
import random
import statistics
import time

import numpy as np

from . import fast
from .cashflows import build_cashflows
from .pricing import dirty_from_yield, prepare, price_bond, yield_from_dirty
from .synthetic import random_bonds, random_settlement


def _pct(xs, p):
    return float(np.percentile(xs, p))


def run(n_batch: int = 50000, n_single: int = 2000, seed: int = 11) -> dict:
    rng = random.Random(seed)
    uniq = random_bonds(1000, seed=seed, allow_zero=True, allow_amort=True)
    sett = [random_settlement(b, rng) for b in uniq]

    t0 = time.perf_counter()
    for b in uniq:
        build_cashflows(b)
    cold_cf = (time.perf_counter() - t0) / len(uniq)

    lat_price, lat_yield = [], []
    positions = [prepare(b, s) for b, s in zip(uniq, sett)]
    from decimal import Decimal

    y = Decimal("0.0725")
    for i in range(n_single):
        pos = positions[i % len(positions)]
        t = time.perf_counter()
        d = dirty_from_yield(pos, y)
        lat_price.append(time.perf_counter() - t)
        if any(leg.t > 0 for leg in pos.legs):
            t = time.perf_counter()
            yield_from_dirty(pos, d)
            lat_yield.append(time.perf_counter() - t)

    t0 = time.perf_counter()
    comp = [fast.compile_position(p) for p in positions]
    compile_per = (time.perf_counter() - t0) / len(positions)
    reps = n_batch // len(comp)
    big = fast.pack(comp * reps)
    yv = np.full(len(big), 0.0725)
    t0 = time.perf_counter()
    dirty = fast.dirty_from_yield(big, yv)
    t_price = time.perf_counter() - t0
    t0 = time.perf_counter()
    ys = fast.yield_from_dirty(big, dirty)
    t_yield = time.perf_counter() - t0
    t0 = time.perf_counter()
    fast.risk(big, ys)
    t_risk = time.perf_counter() - t0
    parity = float(np.max(np.abs(ys - 0.0725)))
    dec = [float(dirty_from_yield(p, y)) for p in positions]
    rel = float(np.max(np.abs(np.array(dec) - dirty[: len(positions)]) / np.array(dec)))

    return {
        "environment": {
            "python": platform.python_version(),
            "machine": platform.machine(),
            "processor": platform.processor() or "n/a",
            "numpy": np.__version__,
        },
        "assumptions": {
            "bonds": "seeded synthetic: freq {0,1,2,4,12}, all day counts, random calendars, ~15% amortizing",
            "yield": 0.0725,
            "unique_bonds": len(uniq),
            "batch_size": len(big),
            "seed": seed,
        },
        "decimal_engine": {
            "cashflow_build_us_per_bond_cold": cold_cf * 1e6,
            "price_from_yield_us_p50": _pct(lat_price, 50) * 1e6,
            "price_from_yield_us_p99": _pct(lat_price, 99) * 1e6,
            "yield_solve_us_p50": _pct(lat_yield, 50) * 1e6,
            "yield_solve_us_p99": _pct(lat_yield, 99) * 1e6,
            "price_per_sec": 1.0 / statistics.mean(lat_price),
        },
        "numpy_engine": {
            "compile_us_per_bond": compile_per * 1e6,
            "price_per_sec": len(big) / t_price,
            "yield_solve_per_sec": len(big) / t_yield,
            "risk_per_sec": len(big) / t_risk,
            "batch_price_ms": t_price * 1e3,
            "batch_yield_ms": t_yield * 1e3,
        },
        "parity": {"max_abs_yield_roundtrip_error": parity, "max_rel_dirty_error_vs_decimal": rel},
    }


def main():
    print(json.dumps(run(), indent=2))


if __name__ == "__main__":
    main()
