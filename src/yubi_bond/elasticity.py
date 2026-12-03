import numpy as np


def estimate_demand_elasticity(prices, quantities, n_boot: int = 1000, seed: int = 7) -> dict:
    p = np.asarray(prices, dtype=float)
    q = np.asarray(quantities, dtype=float)
    if p.shape != q.shape or p.ndim != 1:
        raise ValueError("prices and quantities must be 1-D arrays of equal length")
    if p.size < 4:
        raise ValueError("at least 4 observations required")
    if not (np.all(np.isfinite(p)) and np.all(np.isfinite(q))) or np.any(p <= 0) or np.any(q <= 0):
        raise ValueError("prices and quantities must be finite and positive")
    x, y = np.log(p), np.log(q)
    if np.ptp(x) < 1e-12:
        raise ValueError("prices have no variation")
    slope, intercept, resid = _ols(x, y)
    n = x.size
    sxx = np.sum((x - x.mean()) ** 2)
    se = float(np.sqrt(np.sum(resid**2) / (n - 2) / sxx))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - float(np.sum(resid**2)) / ss_tot if ss_tot > 0 else 1.0
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        if np.ptp(x[idx]) < 1e-12:
            continue
        boots.append(-_ols(x[idx], y[idx])[0])
    lo, hi = (np.percentile(boots, [2.5, 97.5]) if boots else (np.nan, np.nan))
    eps = -slope
    return {
        "elasticity": float(eps),
        "std_error": se,
        "ci95": [float(lo), float(hi)],
        "r_squared": r2,
        "n": int(n),
        "regime": "elastic" if abs(eps) > 1 else "inelastic" if abs(eps) < 1 else "unit",
        "revenue_change_pct_for_1pct_price_rise": float(((1.01) ** (1 - eps) - 1) * 100),
    }


def _ols(x, y):
    xm, ym = x.mean(), y.mean()
    slope = np.sum((x - xm) * (y - ym)) / np.sum((x - xm) ** 2)
    intercept = ym - slope * xm
    return float(slope), float(intercept), y - (intercept + slope * x)
