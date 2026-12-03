import importlib

import pytest
from fastapi.testclient import TestClient

BOND = {"coupon_rate": 0.0718, "frequency": 2, "dated_date": "2023-08-14", "maturity": "2033-08-14", "day_count": "30/360 US"}


@pytest.fixture()
def client(monkeypatch):
    def make(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        import yubi_bond.api as api

        importlib.reload(api)
        return TestClient(api.create_app(), raise_server_exceptions=False)

    return make


def test_health_and_security_headers(client):
    r = client().get("/healthz")
    assert r.status_code == 200 and r.headers["x-content-type-options"] == "nosniff"


def test_price_from_yield_and_back(client):
    c = client()
    r = c.post("/v1/price", json={"bond": BOND, "settlement": "2026-12-03", "ytm": 0.0725})
    assert r.status_code == 200
    clean = r.json()["clean_price"]
    r2 = c.post("/v1/price", json={"bond": BOND, "settlement": "2026-12-03", "clean_price": clean})
    assert abs(float(r2.json()["ytm"]) - 0.0725) < 1e-6


def test_price_response_is_deterministic(client):
    c = client()
    body = {"bond": BOND, "settlement": "2026-12-03", "ytm": 0.0725}
    assert len({c.post("/v1/price", json=body).text for _ in range(5)}) == 1


def test_curve_pricing(client):
    body = {"bond": BOND, "settlement": "2026-12-03", "curve": {"points": [{"years": 1, "rate": 0.06}, {"years": 10, "rate": 0.07}]}, "z_spread": 0.001}
    r = client().post("/v1/price", json=body)
    assert r.status_code == 200 and r.json()["method"] == "curve"


def test_batch_matches_single(client):
    c = client()
    single = c.post("/v1/price", json={"bond": BOND, "settlement": "2026-12-03", "ytm": 0.0725}).json()
    batch = c.post("/v1/price/batch", json={"items": [{"bond": BOND, "settlement": "2026-12-03", "ytm": 0.0725}] * 3}).json()
    assert abs(batch["clean_price"][0] - float(single["clean_price"])) < 1e-6
    assert len(batch["ytm"]) == 3


def test_cashflows_endpoint(client):
    r = client().post("/v1/cashflows", json={"bond": BOND})
    cfs = r.json()["cashflows"]
    assert len(cfs) == 20 and float(cfs[-1]["principal"]) == 100


def test_elasticity_endpoint(client):
    r = client().post("/v1/elasticity", json={"prices": [98, 99, 100, 101, 102], "quantities": [60, 55, 50, 46, 42]})
    assert r.status_code == 200 and r.json()["elasticity"] > 0


@pytest.mark.parametrize(
    "body",
    [
        {"bond": BOND, "settlement": "2026-12-03"},
        {"bond": BOND, "settlement": "2026-12-03", "ytm": 0.07, "clean_price": 100},
        {"bond": {**BOND, "frequency": 5}, "settlement": "2026-12-03", "ytm": 0.07},
        {"bond": BOND, "settlement": "not-a-date", "ytm": 0.07},
        {"bond": BOND, "settlement": "2026-12-03", "ytm": 0.07, "extra": 1},
        {"bond": BOND, "settlement": "2026-12-03", "z_spread": 0.01, "ytm": 0.07},
    ],
)
def test_invalid_requests_return_422(client, body):
    assert client().post("/v1/price", json=body).status_code == 422


def test_business_rule_errors_are_422_not_500(client):
    r = client().post("/v1/price", json={"bond": BOND, "settlement": "2040-01-01", "ytm": 0.07})
    assert r.status_code == 422 and r.json()["error"] == "unprocessable"


def test_custom_404_and_405(client):
    c = client()
    assert c.get("/nope").json()["error"] == "not_found"
    assert c.get("/v1/price").status_code == 405


def test_rate_limit(client):
    c = client(RATE_LIMIT_PER_MIN="3")
    codes = [c.get("/metrics").status_code for _ in range(5)]
    assert codes[:3] == [200] * 3 and codes[3:] == [429, 429]


def test_https_enforced(client):
    c = client(ENFORCE_HTTPS="1")
    r = c.get("/metrics", follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"].startswith("https://")
    ok = c.get("/metrics", headers={"x-forwarded-proto": "https"}, follow_redirects=False)
    assert ok.status_code == 200 and "strict-transport-security" in ok.headers
    assert c.get("/healthz", follow_redirects=False).status_code == 200


def test_payload_and_batch_limits(client):
    c = client(MAX_BODY_BYTES="100")
    assert c.post("/v1/price", content=b"x" * 500, headers={"content-type": "application/json"}).status_code == 413
    c2 = client(MAX_BATCH="2", MAX_BODY_BYTES="5000000")
    items = [{"bond": BOND, "settlement": "2026-12-03", "ytm": 0.07}] * 3
    assert c2.post("/v1/price/batch", json={"items": items}).status_code == 422


def test_metrics_exposed(client):
    c = client()
    c.get("/healthz")
    assert 'requests_total{path="/healthz",status="200"}' in c.get("/metrics").text
