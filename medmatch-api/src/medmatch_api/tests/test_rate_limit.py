from fastapi.testclient import TestClient

from medmatch_api.config import Settings
from medmatch_api.main import app
from medmatch_api.rate_limit import RateLimiter


def test_hourly_and_daily_limits() -> None:
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])

    assert limiter.check("a", 2, 3) == 0
    assert limiter.check("a", 2, 3) == 0
    assert limiter.check("a", 2, 3) == 3600
    assert limiter.check("b", 2, 3) == 0
    assert limiter.check("c", 2, 3) == 86400  # everyone together

    now[0] = 86401
    assert limiter.check("a", 2, 3) == 0


def test_endpoint_returns_429_with_retry_after() -> None:
    app.state.settings = Settings(_env_file=None, rate_limit_per_hour=1)
    client = TestClient(app)
    files = {"file": ("x.txt", b"not an invoice", "text/plain")}

    assert client.post("/api/try/extract", files=files).status_code == 422
    blocked = client.post("/api/try/extract", files=files)

    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
