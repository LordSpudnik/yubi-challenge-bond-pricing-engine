import random
from datetime import date
from decimal import Decimal

import numpy as np

from yubi_bond import fast
from yubi_bond.pricing import dirty_from_yield, prepare, risk, yield_from_dirty
from yubi_bond.synthetic import random_bonds, random_settlement


def _cases(n, seed):
    rng = random.Random(seed)
    out = []
    for b in random_bonds(n, seed=seed):
        pos = prepare(b, random_settlement(b, rng))
        if any(leg.t > 0 for leg in pos.legs):
            out.append(pos)
    return out


def test_price_parity_with_decimal_engine():
    ps = _cases(300, 2)
    batch = fast.pack([fast.compile_position(p) for p in ps])
    ys = np.random.default_rng(0).uniform(0.0, 0.2, len(ps))
    got = fast.dirty_from_yield(batch, ys)
    for p, y, g in zip(ps, ys, got):
        ref = float(dirty_from_yield(p, Decimal(float(y))))
        assert abs(g - ref) / ref < 1e-12


def test_yield_parity_and_risk():
    ps = _cases(200, 4)
    batch = fast.pack([fast.compile_position(p) for p in ps])
    y = np.full(len(ps), 0.0725)
    dirty = fast.dirty_from_yield(batch, y)
    solved = fast.yield_from_dirty(batch, dirty)
    assert np.max(np.abs(solved - y)) < 1e-9
    r = fast.risk(batch, y)
    for i, p in enumerate(ps[:50]):
        ref = risk(p, Decimal("0.0725"))
        assert abs(r["mod_duration"][i] - float(ref["mod_duration"])) < 1e-9
        assert abs(r["convexity"][i] - float(ref["convexity"])) < 1e-8


def test_padding_does_not_change_results():
    ps = _cases(40, 6)
    y = np.full(1, 0.06)
    singles = [fast.dirty_from_yield(fast.pack([fast.compile_position(p)]), y)[0] for p in ps]
    together = fast.dirty_from_yield(fast.pack([fast.compile_position(p) for p in ps]), np.full(len(ps), 0.06))
    assert np.allclose(singles, together, rtol=0, atol=1e-12)
