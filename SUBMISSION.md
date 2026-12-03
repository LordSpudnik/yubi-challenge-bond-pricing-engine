# Problem 1 – High-Precision Bond Pricing Engine

**Candidate Name:** Subash Venkat
**Institution & Roll Identifier:** Vellore Institute of Technology, Chennai | 23BCE1798
**GitHub Repository Link:** https://github.com/LordSpudnik/yubi-challenge-bond-pricing-engine
**Target Commit Hash:** 7f0a6bf3a1bc58cdde9b560a3e78def4b13e1990

## 1. Problem Definition
Price fixed-income instruments exactly as their term sheets specify: day-count fractions, business-day rolls, stub periods, amortization, accrued interest, yield/price conversion, risk, curve-based valuation and price elasticity of demand. Results must be deterministic, reproducible and fast in batch.

## 2. Solution Approach with Use Case
1. User submits a term sheet (JSON) plus settlement date and one quote: yield, clean price, or a zero curve (optionally with a z-spread).
2. The engine validates the bond, builds the cash-flow schedule, and returns clean/dirty price, accrued, yield, duration, convexity, DV01 and yield elasticity.
3. Trading desks send thousands of bonds to `/v1/price/batch` for vectorized repricing.
4. Demand elasticity is estimated from observed (price, quantity) order data with a bootstrap confidence interval.

Trade-offs: two engines. A 40-digit `Decimal` reference engine gives settlement-grade, platform-independent results. A NumPy float64 engine gives throughput. Tests lock them together at 1e-12 relative error. Floats alone were rejected because results differ across CPUs and compilers; Decimal alone is too slow for batches.

## 3. User Interface Design
Headless by design: JSON REST API (`/docs` for OpenAPI) and a CLI. No browser UI, so web-page concerns (cookies, SEO) do not apply.

## 4. System Architecture & Technical Approach
- Price = Σ CFᵢ·(1+y/f)^(−tᵢ), with tᵢ = w + k, where w is the fraction of the current period left (street convention). Final period uses simple interest 1/(1+y·w/f). Zero-coupon bonds use a compounding frequency.
- Yield solve: safeguarded Newton (bracket plus bisection fallback). Price is convex and decreasing in y, so a root is always bracketed.
- Risk: analytic first and second derivatives; DV01 = −dP/dy·1bp.
- Curve: linear interpolation on continuous zero rates, z-spread by bisection.
- Elasticity: log-log OLS, ε = −slope, seeded bootstrap 95% CI. Also yield elasticity ε(P,y) = −ModDur·y.
- Day counts: ACT/360, ACT/365F, 30/360 US, 30E/360, ACT/ACT ISDA, ACT/ACT ICMA. Rolls: following, modified following, preceding, unadjusted. Schedules generate backward from maturity with EOM and short first stubs.
- Cash flows are cached per immutable bond (LRU), so repeat quotes skip schedule generation.

## 5. Invariants, Concurrency & Edge Conditions
Invariants (tested): par bond prices at 100 on a coupon date; clean + accrued = dirty; price strictly decreases in yield; yield(price(y)) = y to 1e-20 (Decimal); principal sums to 100; identical inputs give byte-identical output; Decimal and NumPy agree to 1e-12.
Edge cases: Feb/EOM 30/360 rules, leap years, stubs, holidays, amortization, negative yields, last-period simple interest, settlement on a coupon date, settlement between accrual end and adjusted pay date, malformed or NaN input, unsolvable prices, oversized payloads, rate-limit bursts. The engine holds no shared mutable state apart from a thread-safe LRU cache, so it is safe under concurrent requests.

## 6. Empirical Benchmarks & Performance Metrics
Environment: Python 3.12.3, NumPy 2.5.4, 1 vCPU x86_64 sandbox. Data: 1,000 seeded synthetic bonds (all day counts and frequencies, ~15% amortizing), yield 7.25%. Reproduce with `make bench`.
- Decimal price from yield: p50 0.62 ms, p99 8.9 ms (300-leg monthly bonds), ~770/s.
- Decimal yield solve: p50 5.8 ms.
- Cold cash-flow build: 0.33 ms/bond.
- NumPy batch (50,000 bonds): 130k prices/s, 64k risk sets/s, 10k yield solves/s.
- Round-trip yield error 8e-14; dirty-price parity 1.3e-14.
- Test suite: 73 tests, about 4 s.

## 7. Trade-Off Analysis & Scalability Limits
- Precision vs speed: dual engines add code but give an audit trail.
- Padding wastes work: one 360-leg bond makes every row 360 wide. At 10× scale this and Python-level cash-flow compilation dominate. Fix: bucket bonds by leg count, vectorize schedule generation, shard across processes.
- The yield solver is the slowest path (bisection fallbacks). Fix: better initial guess from current yield, and Halley steps.
- Rate limiting and metrics are in-process; at scale move them to a gateway and Prometheus.
- The elasticity model is constant-elasticity; kinked demand needs a different estimator.

## 8. AI Assistance Audit Log
Tools: Claude (code generation and review).
- A generated test expected 183/360 for 30/360 US from 28 Feb to 31 Aug. The engine returned 0.5 and was correct: 28 Feb 2025 is the last day of February, so it maps to day 30, giving 180 days. The test was fixed.
- Generated tests built Decimals under Python's default 28-digit context, causing false failures against the 40-digit engine. Fixed with a shared test fixture using the engine context.
- A generated bootstrap CI test missed the true value because prices spanned only ±5%. Replaced with a 40-replication coverage test.
