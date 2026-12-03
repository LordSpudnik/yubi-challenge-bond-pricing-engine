from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ._ctx import CTX
from .curve import ZeroCurve, price_from_curve, z_spread_from_clean
from .elasticity import estimate_demand_elasticity
from .instrument import Bond, Dec
from .pricing import PriceResult, price_bond

DP = {"price": 6, "yield": 10, "risk": 6}


def q(v: Decimal, dp: int) -> str:
    with localcontext(CTX):
        return str(v.quantize(Decimal(1).scaleb(-dp), rounding=ROUND_HALF_UP))


class PriceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bond: Bond
    settlement: date
    ytm: Dec | None = None
    clean_price: Dec | None = Field(default=None, gt=0)
    curve: ZeroCurve | None = None
    z_spread: Dec | None = None

    @model_validator(mode="after")
    def _modes(self):
        if self.curve is None:
            if (self.ytm is None) == (self.clean_price is None):
                raise ValueError("provide exactly one of ytm or clean_price")
            if self.z_spread is not None:
                raise ValueError("z_spread requires a curve")
        else:
            if self.ytm is not None:
                raise ValueError("ytm cannot be combined with a curve")
            if self.clean_price is not None and self.z_spread is not None:
                raise ValueError("provide clean_price or z_spread with a curve, not both")
        return self


def fmt_result(r: PriceResult) -> dict:
    return {
        "ytm": q(r.ytm, DP["yield"]),
        "clean_price": q(r.clean, DP["price"]),
        "dirty_price": q(r.dirty, DP["price"]),
        "accrued_interest": q(r.accrued, DP["price"]),
        "modified_duration": q(r.mod_duration, DP["risk"]),
        "macaulay_duration": q(r.macaulay_duration, DP["risk"]),
        "convexity": q(r.convexity, DP["risk"]),
        "dv01_per_100": q(r.dv01, DP["risk"]),
        "yield_elasticity": q(r.yield_elasticity, DP["risk"]),
        "market_value": q(r.market_value, 2),
    }


def price(req: PriceRequest) -> dict:
    if req.curve is None:
        return {"method": "yield", **fmt_result(price_bond(req.bond, req.settlement, ytm=req.ytm, clean_price=req.clean_price))}
    if req.clean_price is not None:
        z = z_spread_from_clean(req.bond, req.settlement, req.curve, req.clean_price)
        res = price_from_curve(req.bond, req.settlement, req.curve, z)
    else:
        z = req.z_spread or Decimal(0)
        res = price_from_curve(req.bond, req.settlement, req.curve, z)
    return {
        "method": "curve",
        "z_spread": q(z, DP["yield"]),
        "clean_price": q(res["clean"], DP["price"]),
        "dirty_price": q(res["dirty"], DP["price"]),
        "accrued_interest": q(res["accrued"], DP["price"]),
    }


class ElasticityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prices: list[float] = Field(min_length=4, max_length=100000)
    quantities: list[float] = Field(min_length=4, max_length=100000)


def elasticity(req: ElasticityRequest) -> dict:
    return estimate_demand_elasticity(req.prices, req.quantities)
