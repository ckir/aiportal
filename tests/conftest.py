from datetime import UTC, datetime

import pytest

from aiportal.gateway import GatewayClient
from aiportal.roster import load_roster
from aiportal.settings import load_settings
from aiportal.testing.standin import StandInGateway


@pytest.fixture
def roster():
    return load_roster(load_settings({}).roster_file)


KEY = "freellmapi-test-secret-999"
MSG = [{"role": "user", "content": "private-prompt-4f1c"}]


@pytest.fixture
def g():
    return StandInGateway()


@pytest.fixture
def client(g, tmp_path):
    with GatewayClient(
        "http://standin",
        KEY,
        transport=g.transport,
        call_log=tmp_path / "logs" / "calls.jsonl",
        clock=lambda: datetime(2026, 12, 23, 12, 0, tzinfo=UTC),
    ) as gateway_client:
        yield gateway_client
