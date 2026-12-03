# Yubi Bond Pricing Engine

Deterministic, high-precision bond pricing for term-sheet-driven fixed income. Handles day-count conventions, business-day calendars, stub periods, amortization, accrued interest, yield and price conversion, duration and convexity, curve-based valuation with z-spread, and price elasticity of demand.

Built for the Yubi Engineering Campus Challenge, Problem 1.

## Run it

```bash
make run
```

Builds the container and runs the full pipeline on `data/sample_bonds.json`: prices eight bonds, values three against a zero curve, estimates demand elasticity, runs invariant self-checks and a quick benchmark. Runs in about 15 seconds once the image is built.

| Command | What it does |
|---|---|
| `make run` | End-to-end demo on sample data |
| `make test` | Full test suite in the container |
| `make bench` | Full benchmark, prints JSON |
| `make serve` | REST API on port 8000 (docs at `/docs`) |
| `make local-run` / `make local-test` | Same without Docker (Python 3.12) |

## Architecture

```
term sheet (JSON) ──► Bond (validated, immutable)
                          │
                 schedule.py ── calendars.py ── daycount.py
                          │
                  cashflows.py  (LRU-cached per bond)
                          │
                    pricing.py ──► Position (time-weighted legs, accrued)
                    │        │
        Decimal engine      fast.py (NumPy batch engine)
        pricing.py          pack ► Newton/bisection ► risk
        curve.py                  │
                    └──── parity enforced by tests ────┘
                          │
              service.py / batch.py ──► api.py (FastAPI) / cli.py
```

| Module | Role |
|---|---|
| `daycount.py` | ACT/360, ACT/365F, 30/360 US, 30E/360, ACT/ACT ISDA, ACT/ACT ICMA |
| `calendars.py`, `schedule.py` | Holidays, business-day rolls, EOM, backward schedule with short first stub |
| `instrument.py` | Strict term-sheet validation |
| `cashflows.py` | Coupons, amortization, pay dates |
| `pricing.py` | 40-digit Decimal price, yield, risk |
| `fast.py` | Vectorized float64 batch engine |
| `curve.py` | Zero curve, curve price, z-spread |
| `elasticity.py` | Log-log demand elasticity with bootstrap CI |
| `api.py` | REST API with hardening |

## Pricing model

- Dirty price = Σ cashflow × (1 + y/f)^(−t), where t counts coupon periods from settlement (street convention).
- The final coupon period uses simple interest: 1 / (1 + y·w/f).
- Clean = dirty − accrued. Prices are per 100 face.
- Output rounding is half-up at the edge only. Internal math is never rounded.
- Modified duration, Macaulay duration, convexity and DV01 are analytic.
- Yield elasticity of price = −modified duration × yield.
- Demand elasticity ε = −d ln Q / d ln P, estimated by log-log regression with a seeded bootstrap interval.

## API

```bash
curl -s localhost:8000/v1/price -H 'content-type: application/json' -d '{
  "bond": {"coupon_rate": "0.0718", "frequency": 2, "dated_date": "2023-08-14",
           "maturity": "2033-08-14", "day_count": "30/360 US"},
  "settlement": "2026-12-03",
  "ytm": "0.0725"
}'
```

| Endpoint | Purpose |
|---|---|
| `POST /v1/price` | Price from `ytm`, `clean_price`, or `curve` (+ optional `z_spread`) |
| `POST /v1/price/batch` | Vectorized pricing for up to `MAX_BATCH` bonds |
| `POST /v1/cashflows` | Full cash-flow schedule |
| `POST /v1/elasticity` | Demand elasticity from price and quantity series |
| `GET /healthz`, `GET /metrics` | Liveness and request metrics |

Send decimals as strings to avoid float parsing drift. Responses return decimals as strings.

### Configuration

| Variable | Default | Meaning |
|---|---|---|
| `ENFORCE_HTTPS` | `0` | Redirect non-HTTPS requests (uses `X-Forwarded-Proto`) |
| `RATE_LIMIT_PER_MIN` | `600` | Per-client request cap |
| `MAX_BODY_BYTES` | `5000000` | Request size cap |
| `MAX_BATCH` | `5000` | Batch item cap |
| `PORT` | `8000` | Listen port |

No secrets are required or stored. All configuration is environment-based.

### Hardening

Input validation on every field, unknown fields rejected, security headers, HSTS over HTTPS, rate limiting, payload caps, custom JSON 404/405/422 handlers, request metrics.

## Invariants under test

- Par bond prices at 100 on a coupon date.
- Clean + accrued = dirty.
- Price strictly decreases as yield rises.
- Yield round-trips to 1e-20 in the Decimal engine.
- Principal sums to face value.
- Identical inputs give identical output, including across threads.
- Decimal and NumPy engines agree to 1e-12.
- Fuzz tests on seeded random bonds covering all conventions.

## Benchmarks

Python 3.12.3, NumPy 2.5.4, one x86_64 vCPU. 1,000 seeded synthetic bonds, yield 7.25%. Regenerate with `make bench`.

| Metric | Result |
|---|---|
| Decimal price from yield, p50 / p99 | 0.62 ms / 8.9 ms |
| Decimal yield solve, p50 | 5.8 ms |
| NumPy batch price (50k bonds) | 130k/s |
| NumPy batch risk | 64k/s |
| NumPy batch yield solve | 10k/s |
| Cold cash-flow build | 0.33 ms/bond |
| Yield round-trip error (NumPy) | 8e-14 |
| Dirty price parity vs Decimal | 1.3e-14 |

## Known limits

- One calendar per bond, supplied as a holiday list.
- Fixed-rate and zero-coupon instruments only. No floaters or callables.
- Short first stubs only. Long stubs are not generated.
- Batch padding wastes work on mixed-length portfolios.
- Rate limiting is per process.

## Layout

```
├── README.md
├── SUBMISSION.md
├── Dockerfile
├── Makefile
├── requirements.txt
├── pyproject.toml
├── data/sample_bonds.json
├── src/yubi_bond/
└── tests/
```

## License

MIT
