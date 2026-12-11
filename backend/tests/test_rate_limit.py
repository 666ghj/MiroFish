from flask import Flask

from app import create_app
from app.config import Config
from app.utils.rate_limit import FixedWindowLimiter, rate_limit


class SmallLimitConfig(Config):
    RATE_LIMIT_LLM_PER_MINUTE = 1
    RATE_LIMIT_SIMULATION_PER_MINUTE = 1


class DisabledLimitConfig(Config):
    RATE_LIMIT_ENABLED = False
    RATE_LIMIT_LLM_PER_MINUTE = 1


def _post_report(client, **kwargs):
    return client.post("/api/report/generate", json={}, **kwargs)


def test_limiter_allows_the_limit_then_blocks_until_the_window_ends():
    now = [100.0]
    limiter = FixedWindowLimiter({"llm": 2}, window_seconds=60, clock=lambda: now[0])

    assert limiter.check("llm", "1.1.1.1") is None
    assert limiter.check("llm", "1.1.1.1") is None
    wait = limiter.check("llm", "1.1.1.1")
    assert 0 < wait <= 60

    now[0] += 30
    assert limiter.check("llm", "1.1.1.1") is not None

    now[0] += 30
    assert limiter.check("llm", "1.1.1.1") is None


def test_limiter_counts_each_client_and_bucket_separately():
    now = [0.0]
    limiter = FixedWindowLimiter(
        {"llm": 1, "simulation": 1}, window_seconds=60, clock=lambda: now[0]
    )

    assert limiter.check("llm", "1.1.1.1") is None
    assert limiter.check("llm", "1.1.1.1") is not None
    assert limiter.check("llm", "2.2.2.2") is None
    assert limiter.check("simulation", "1.1.1.1") is None


def test_limiter_allows_unknown_or_zero_limits():
    limiter = FixedWindowLimiter({"llm": 0, "simulation": 5}, window_seconds=60)

    assert limiter.check("llm", "1.1.1.1") is None
    assert limiter.check("unknown", "1.1.1.1") is None


def test_llm_route_returns_429_after_the_limit():
    client = create_app(SmallLimitConfig).test_client()

    first = _post_report(client)
    second = _post_report(client)

    assert first.status_code == 400
    assert second.status_code == 429
    body = second.get_json()
    assert body["success"] is False
    assert body["error"]
    assert int(second.headers["Retry-After"]) >= 1


def test_simulation_bucket_does_not_share_the_llm_bucket():
    client = create_app(SmallLimitConfig).test_client()

    _post_report(client)
    assert _post_report(client).status_code == 429

    first_start = client.post("/api/simulation/start", json={})
    second_start = client.post("/api/simulation/start", json={})
    assert first_start.status_code != 429
    assert second_start.status_code == 429


def test_another_client_address_is_not_blocked():
    client = create_app(SmallLimitConfig).test_client()

    for address in ("10.0.0.1", "10.0.0.1"):
        _post_report(client, environ_base={"REMOTE_ADDR": address})
    assert _post_report(
        client, environ_base={"REMOTE_ADDR": "10.0.0.1"}
    ).status_code == 429

    other = _post_report(client, environ_base={"REMOTE_ADDR": "10.0.0.2"})
    assert other.status_code == 400


def test_disabled_limiter_does_not_block():
    client = create_app(DisabledLimitConfig).test_client()

    for _ in range(3):
        assert _post_report(client).status_code == 400


def test_route_on_an_app_without_a_limiter_is_not_blocked():
    app = Flask(__name__)

    @app.route("/limited", methods=["POST"])
    @rate_limit("llm")
    def limited():
        return {"success": True}

    client = app.test_client()
    for _ in range(3):
        assert client.post("/limited").status_code == 200
