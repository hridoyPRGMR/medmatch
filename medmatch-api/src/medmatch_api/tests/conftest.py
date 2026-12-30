import pytest

from medmatch_api.rate_limit import limiter


@pytest.fixture(autouse=True)
def fresh_rate_limit():
    limiter.total.clear()
    limiter.visitors.clear()
