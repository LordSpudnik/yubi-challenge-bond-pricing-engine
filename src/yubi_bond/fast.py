from dataclasses import dataclass
from datetime import date

import numpy as np

from .instrument import Bond
from .pricing import Position, prepare


def compile_position(pos: Position) -> tuple[np.ndarray, np.ndarray, float, bool, float]:
    t = np.array([float(leg.t) for leg in pos.legs])
    a = np.array([float(leg.amount) for leg in pos.legs])
    return t, a, float(pos.freq), pos.simple, float(pos.accrued)


def compile_bond(bond: Bond, settle: date):
    return compile_position(prepare(bond, settle))


@dataclass(frozen=True)
class Batch:
    T: np.ndarray
    A: np.ndarray
    F: np.ndarray
    S: np.ndarray
    ACC: np.ndarray

    def __len__(self) -> int:
        return self.F.shape[0]

    def take(self, idx) -> "Batch":
        return Batch(self.T[idx], self.A[idx], self.F[idx], self.S[idx], self.ACC[idx])


def pack(compiled: list) -> Batch:
    n = len(compiled)
    k = max(len(c[0]) for c in compiled)
    T = np.zeros((n, k))
    A = np.zeros((n, k))
    F = np.empty(n)
    S = np.empty(n, dtype=bool)
    ACC = np.empty(n)
    for i, (t, a, f, s, acc) in enumerate(compiled):
        T[i, : len(t)] = t
        A[i, : len(a)] = a
        F[i], S[i], ACC[i] = f, s, acc
    return Batch(T, A, F, S, ACC)


def _eval(b: Batch, y: np.ndarray, order: int = 0):
    r = (y / b.F)[:, None]
    base = 1.0 + r
    tf = b.T / b.F[:, None]
    sim = 1.0 / (1.0 + r * b.T)
    cmp_ = base ** (-b.T)
    S = b.S[:, None]
    df = np.where(S, sim, cmp_)
    p = (b.A * df).sum(axis=1)
    if order == 0:
        return p
    d1 = -(b.A * tf * np.where(S, sim * sim, cmp_ / base)).sum(axis=1)
    d2 = (b.A * np.where(S, 2.0 * tf * tf * sim**3, b.T * (b.T + 1.0) / (b.F[:, None] ** 2) * cmp_ / (base * base))).sum(axis=1)
    return p, d1, d2, df


def dirty_from_yield(b: Batch, y: np.ndarray) -> np.ndarray:
    return _eval(b, np.asarray(y, dtype=float))


def yield_from_dirty(b: Batch, dirty: np.ndarray, max_iter: int = 200) -> np.ndarray:
    dirty = np.asarray(dirty, dtype=float)
    n = len(b)
    lo = -b.F / 2.0
    hi = np.full(n, 50.0)
    y = np.full(n, 0.05)
    for _ in range(max_iter):
        p, d1, _, _ = _eval(b, y, 1)
        err = p - dirty
        done = np.abs(err) <= 1e-13 * dirty
        if done.all():
            break
        lo = np.where(err > 0, y, lo)
        hi = np.where(err < 0, y, hi)
        with np.errstate(all="ignore"):
            ny = y - err / d1
        bad = ~np.isfinite(ny) | (ny < lo) | (ny > hi)
        ny = np.where(bad, 0.5 * (lo + hi), ny)
        y = np.where(done, y, ny)
    return y


def risk(b: Batch, y: np.ndarray) -> dict:
    p, d1, d2, df = _eval(b, y, 2)
    mac = (b.A * df * b.T / b.F[:, None]).sum(axis=1) / p
    return {"mod_duration": -d1 / p, "macaulay_duration": mac, "convexity": d2 / p, "dv01": -d1 * 1e-4}
