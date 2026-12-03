import datetime as dt
import math
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from .calendars import BDC, Calendar
from .daycount import DayCount
from .schedule import generate_dates


def _dec(v):
    if isinstance(v, bool):
        raise ValueError("boolean is not a number")
    try:
        if isinstance(v, float):
            if not math.isfinite(v):
                raise ValueError("non-finite number")
            return Decimal(repr(v))
        if isinstance(v, (int, str)):
            return Decimal(str(v).strip())
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc
    return v


Dec = Annotated[Decimal, BeforeValidator(_dec)]


class Amortization(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    date: dt.date
    fraction: Dec = Field(gt=0, lt=1)


class Bond(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    isin: str | None = Field(default=None, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    notional: Dec = Field(default=Decimal(100), gt=0, le=Decimal("1e12"))
    coupon_rate: Dec = Field(ge=0, le=1)
    frequency: Literal[0, 1, 2, 4, 12]
    dated_date: dt.date
    maturity: dt.date
    day_count: DayCount
    bdc: BDC = BDC.FOLLOWING
    eom: bool = True
    holidays: tuple[dt.date, ...] = Field(default=(), max_length=5000)
    amortization: tuple[Amortization, ...] = Field(default=(), max_length=500)
    compounding: Literal[1, 2, 4, 12] | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.maturity <= self.dated_date:
            raise ValueError("maturity must be after dated_date")
        if (self.maturity - self.dated_date).days > 36600:
            raise ValueError("tenor above 100 years")
        if self.frequency == 0:
            if self.coupon_rate != 0:
                raise ValueError("zero-coupon bond requires coupon_rate 0")
            if self.day_count is DayCount.ACT_ACT_ICMA:
                raise ValueError("ACT/ACT ICMA needs a coupon frequency")
            if self.amortization:
                raise ValueError("zero-coupon bond cannot amortize")
        elif self.compounding not in (None, self.frequency):
            raise ValueError("compounding must equal frequency for coupon bonds")
        if self.amortization:
            valid = set(generate_dates(self.dated_date, self.maturity, self.frequency, self.eom)[1:-1])
            seen = None
            total = Decimal(0)
            for a in self.amortization:
                if a.date not in valid:
                    raise ValueError("amortization date must be an interim coupon date")
                if seen is not None and a.date <= seen:
                    raise ValueError("amortization dates must be strictly increasing")
                seen = a.date
                total += a.fraction
            if total >= 1:
                raise ValueError("amortization fractions must sum to less than 1")
        return self

    @property
    def calendar(self) -> Calendar:
        return Calendar(frozenset(self.holidays))

    @property
    def y_freq(self) -> int:
        return self.frequency or self.compounding or 1
