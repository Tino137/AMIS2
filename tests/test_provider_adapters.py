from datetime import timezone
from decimal import Decimal

import pytest

from amis.provider_adapters import FmpHistoricalAdapter, ProviderError, TwelveDataAdapter


class FakeClient:
    def __init__(self, payload):
        self.payload = payload
    def get(self, url):
        assert url.startswith("https://")
        return self.payload


def test_twelve_data_normalizes_bars_to_utc() -> None:
    adapter = TwelveDataAdapter("fake", client=FakeClient({
        "values": [{"datetime": "2026-12-21 10:00:00", "open": "1.1",
                    "high": "1.2", "low": "1.0", "close": "1.15", "volume": "10"}]
    }))
    bars = adapter.fetch_bars("EUR/USD")
    assert bars[0].timestamp.tzinfo == timezone.utc
    assert bars[0].close == Decimal("1.15")


def test_twelve_data_rejects_provider_error_shape() -> None:
    adapter = TwelveDataAdapter("fake", client=FakeClient({"status": "error"}))
    with pytest.raises(ProviderError):
        adapter.fetch_bars("EUR/USD")


def test_fmp_historical_parses_eod() -> None:
    adapter = FmpHistoricalAdapter("fake", client=FakeClient([
        {"date": "2026-12-21", "open": 10, "high": 11, "low": 9,
         "close": 10.5, "volume": 1000}
    ]))
    bars = adapter.fetch_bars("SPY")
    assert bars[0].close == Decimal("10.5")
