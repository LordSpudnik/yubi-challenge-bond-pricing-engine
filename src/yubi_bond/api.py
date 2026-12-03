import os
import threading
import time
from collections import defaultdict

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .batch import BatchItem, price_batch
from .cashflows import build_cashflows
from .instrument import Bond
from .service import ElasticityRequest, PriceRequest, elasticity, price, q
from pydantic import BaseModel, ConfigDict, Field


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


ENFORCE_HTTPS = os.environ.get("ENFORCE_HTTPS", "0") == "1"
RATE_LIMIT = _env_int("RATE_LIMIT_PER_MIN", 600)
MAX_BODY = _env_int("MAX_BODY_BYTES", 5_000_000)
MAX_BATCH = _env_int("MAX_BATCH", 5000)

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}


class RateLimiter:
    def __init__(self, limit: int, window: float = 60.0):
        self.limit, self.window = limit, window
        self.hits: dict[str, list[float]] = defaultdict(lambda: [0.0, 0])
        self.lock = threading.Lock()

    def allow(self, key: str, now: float) -> bool:
        with self.lock:
            rec = self.hits[key]
            if now - rec[0] >= self.window:
                rec[0], rec[1] = now, 0
            rec[1] += 1
            if len(self.hits) > 10000:
                for k in [k for k, v in self.hits.items() if now - v[0] >= self.window]:
                    del self.hits[k]
            return rec[1] <= self.limit


class Metrics:
    def __init__(self):
        self.lock = threading.Lock()
        self.count: dict[tuple[str, int], int] = defaultdict(int)
        self.latency_sum: dict[str, float] = defaultdict(float)

    def observe(self, path: str, status: int, seconds: float):
        with self.lock:
            self.count[(path, status)] += 1
            self.latency_sum[path] += seconds

    def render(self) -> str:
        with self.lock:
            lines = [f'requests_total{{path="{p}",status="{s}"}} {n}' for (p, s), n in sorted(self.count.items())]
            lines += [f'latency_seconds_sum{{path="{p}"}} {v:.6f}' for p, v in sorted(self.latency_sum.items())]
        return "\n".join(lines) + "\n"


class CashflowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bond: Bond


class BatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BatchItem] = Field(min_length=1, max_length=MAX_BATCH)


def create_app() -> FastAPI:
    app = FastAPI(title="Yubi Bond Pricing Engine", version="1.0.0", docs_url="/docs", redoc_url=None)
    limiter = RateLimiter(RATE_LIMIT)
    metrics = Metrics()
    routes = {"/healthz", "/metrics", "/v1/price", "/v1/price/batch", "/v1/cashflows", "/v1/elasticity", "/docs", "/openapi.json"}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        start = time.perf_counter()
        proto = request.headers.get("x-forwarded-proto", request.url.scheme)
        path = request.url.path if request.url.path in routes else "other"
        if ENFORCE_HTTPS and proto != "https" and request.url.path != "/healthz":
            resp = RedirectResponse(str(request.url.replace(scheme="https")), status_code=308)
        elif int(request.headers.get("content-length", 0) or 0) > MAX_BODY:
            resp = JSONResponse({"error": "payload_too_large"}, status_code=413)
        elif request.url.path != "/healthz" and not limiter.allow(request.client.host if request.client else "unknown", time.monotonic()):
            resp = JSONResponse({"error": "rate_limited"}, status_code=429, headers={"Retry-After": "60"})
        else:
            resp = await call_next(request)
        for k, v in HEADERS.items():
            if request.url.path == "/docs" and k == "Content-Security-Policy":
                continue
            resp.headers[k] = v
        if proto == "https":
            resp.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        metrics.observe(path, resp.status_code, time.perf_counter() - start)
        return resp

    @app.exception_handler(RequestValidationError)
    async def on_validation(_, exc: RequestValidationError):
        errs = [{"loc": [str(x) for x in e["loc"]], "msg": e["msg"]} for e in exc.errors()]
        return JSONResponse({"error": "invalid_request", "details": errs}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def on_http(_, exc: StarletteHTTPException):
        if exc.status_code == 404:
            return JSONResponse({"error": "not_found", "hint": "see /docs for available endpoints"}, status_code=404)
        if exc.status_code == 405:
            return JSONResponse({"error": "method_not_allowed"}, status_code=405)
        return JSONResponse({"error": "http_error", "status": exc.status_code}, status_code=exc.status_code)

    @app.exception_handler(ValueError)
    async def on_value(_, exc: ValueError):
        return JSONResponse({"error": "unprocessable", "message": str(exc)}, status_code=422)

    @app.exception_handler(Exception)
    async def on_error(_, exc: Exception):
        return JSONResponse({"error": "internal_error"}, status_code=500)

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/metrics", response_class=PlainTextResponse)
    def get_metrics():
        return metrics.render()

    @app.post("/v1/price")
    def v1_price(req: PriceRequest):
        return price(req)

    @app.post("/v1/price/batch")
    def v1_batch(req: BatchRequest):
        return price_batch(req.items)

    @app.post("/v1/cashflows")
    def v1_cashflows(req: CashflowRequest):
        return {
            "cashflows": [
                {
                    "accrual_start": c.accrual_start.isoformat(),
                    "accrual_end": c.accrual_end.isoformat(),
                    "pay_date": c.pay_date.isoformat(),
                    "outstanding": q(c.outstanding, 6),
                    "interest": q(c.interest, 6),
                    "principal": q(c.principal, 6),
                }
                for c in build_cashflows(req.bond)
            ]
        }

    @app.post("/v1/elasticity")
    def v1_elasticity(req: ElasticityRequest):
        return elasticity(req)

    return app


app = create_app()
