from datetime import date

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import fast
from .instrument import Bond, Dec


class BatchItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bond: Bond
    settlement: date
    ytm: Dec | None = None
    clean_price: Dec | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _one(self):
        if (self.ytm is None) == (self.clean_price is None):
            raise ValueError("provide exactly one of ytm or clean_price")
        return self


def price_batch(items: list[BatchItem]) -> dict:
    from .pricing import prepare

    positions = [prepare(i.bond, i.settlement) for i in items]
    b = fast.pack([fast.compile_position(p) for p in positions])
    y = np.array([float(i.ytm) if i.ytm is not None else np.nan for i in items])
    clean = np.array([float(i.clean_price) if i.clean_price is not None else np.nan for i in items])
    solve = np.isnan(y)
    if solve.any():
        idx = np.flatnonzero(solve)
        y[idx] = fast.yield_from_dirty(b.take(idx), clean[idx] + b.ACC[idx])
    dirty = fast.dirty_from_yield(b, y)
    r = fast.risk(b, y)
    return {
        "ytm": y.tolist(),
        "clean_price": (dirty - b.ACC).tolist(),
        "dirty_price": dirty.tolist(),
        "accrued_interest": b.ACC.tolist(),
        "modified_duration": r["mod_duration"].tolist(),
        "convexity": r["convexity"].tolist(),
        "dv01_per_100": r["dv01"].tolist(),
    }
