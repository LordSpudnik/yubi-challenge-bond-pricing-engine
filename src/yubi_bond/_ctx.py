from decimal import Context, ROUND_HALF_EVEN, localcontext
from functools import wraps

CTX = Context(prec=40, rounding=ROUND_HALF_EVEN, Emin=-999999, Emax=999999)


def exact(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        with localcontext(CTX):
            return fn(*args, **kwargs)

    return wrapper
