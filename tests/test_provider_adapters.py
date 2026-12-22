from datetime import date, timezone
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import pytest

from amis.provider_adapters import FmpHistoricalAdapter, ProviderError, TwelveDataAdapter


class FakeClient:
    def __init__(self, payload):
        self.payload = payload
        self.url = ""

    def get(self, url):
        assert url.startswith("https://")
        self.url = url
        return self.payload


def _bar(timestamp: str = "2026-12-21 10:00:00") -> dict[str, str]:
    return {
        "datetime": timestamp,
        "open": "1.1",
        "high": "1.2",
        "low": "1.0",
        "close": "1.15",
        "volume": "10",
    }


def test_twelve_data_normalizes_bars_to_utc_and_marks_split_adjustment() -> None:
    client = FakeClient({"values": [_bar()]})
    adapter = TwelveDataAdapter("fake", client=client)
    bars = adapter.fetch_bars("AAPL", asset_class="equity")
    query = parse_qs(urlparse(client.url).query)
    assert bars[0].timestamp.tzinfo == timezone.utc
    assert bars[0].close == Decimal("1.15")
    assert bars[0].price_adjustment == "split_adjusted"
    assert query["adjust"] == ["splits"]
    assert query["outputsize"] == ["500"]


def test_twelve_data_bounded_history_does_not_silently_apply_outputsize() -> None:
    client = FakeClient({"values": [_bar("2020-01-02"), _bar("2020-01-03")]})
    adapter = TwelveDataAdapter("fake", client=client)
    bars = adapter.fetch_bars(
        "AAPL",
        asset_class="equity",
        start_date=date(2020, 1, 1),
        end_date=date(2020, 1, 31),
    )
    query = parse_qs(urlparse(client.url).query)
    assert len(bars) == 2
    assert query["start_date"] == ["2020-01-01"]
    assert query["end_date"] == ["2020-01-31"]
    assert "outputsize" not in query


def test_twelve_data_intraday_is_explicitly_unadjusted_and_utc() -> None:
    client = FakeClient({"values": [_bar("2026-12-21 10:00:00")]})
    adapter = TwelveDataAdapter("fake", client=client)
    bars = adapter.fetch_bars("AAPL", interval="5min", asset_class="equity")
    query = parse_qs(urlparse(client.url).query)
    assert query["adjust"] == ["none"]
    assert query["timezone"] == ["UTC"]
    assert bars[0].price_adjustment == "raw"


def test_twelve_data_forex_has_no_equity_adjustment_semantics() -> None:
    adapter = TwelveDataAdapter("fake", client=FakeClient({"values": [_bar()]}))
    bars = adapter.fetch_bars("EUR/USD", asset_class="forex")
    assert bars[0].price_adjustment == "not_applicable"


def test_twelve_data_rejects_incomplete_or_reversed_date_ranges() -> None:
    adapter = TwelveDataAdapter("fake", client=FakeClient({"values": []}))
    with pytest.raises(ValueError):
        adapter.fetch_bars(
            "AAPL", asset_class="equity", start_date=date(2020, 1, 1)
        )
    with pytest.raises(ValueError):
        adapter.fetch_bars(
            "AAPL",
            asset_class="equity",
            start_date=date(2021, 1, 1),
            end_date=date(2020, 1, 1),
        )


def test_twelve_data_rejects_provider_cap_to_prevent_silent_truncation() -> None:
    adapter = TwelveDataAdapter(
        "fake", client=FakeClient({"values": [_bar()] * 5000})
    )
    with pytest.raises(ProviderError, match="5,000-bar"):
        adapter.fetch_bars(
            "AAPL",
            asset_class="equity",
            start_date=date(2000, 1, 1),
            end_date=date(2026, 12, 31),
        )


def test_twelve_data_rejects_provider_error_shape() -> None:
    adapter = TwelveDataAdapter("fake", client=FakeClient({"status": "error"}))
    with pytest.raises(ProviderError):
        adapter.fetch_bars("EUR/USD", asset_class="forex")


def test_fmp_historical_parses_eod() -> None:
    adapter = FmpHistoricalAdapter(
        "fake",
        client=FakeClient(
            [
                {
                    "date": "2026-12-21",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "volume": 1000,
                }
            ]
        ),
    )
    bars = adapter.fetch_bars("SPY")
    assert bars[0].close == Decimal("10.5")
    assert bars[0].price_adjustment == "unknown"



def test_twelve_data_parses_split_factors_without_reinterpreting_them() -> None:
    client = FakeClient(
        {
            "meta": {"symbol": "AAPL", "currency": "USD"},
            "splits": [
                {
                    "date": "2020-08-31",
                    "description": "4-for-1 split",
                    "ratio": 0.25,
                    "from_factor": 4,
                    "to_factor": 1,
                }
            ],
        }
    )
    adapter = TwelveDataAdapter("fake", client=client)
    events = adapter.fetch_splits("AAPL")
    query = parse_qs(urlparse(client.url).query)
    assert query["range"] == ["full"]
    assert len(events) == 1
    assert events[0].effective_date == date(2020, 8, 31)
    assert events[0].ratio == Decimal("0.25")
    assert events[0].from_factor == Decimal("4")
    assert events[0].to_factor == Decimal("1")


def test_twelve_data_parses_dividend_ex_date_and_unadjusted_amount() -> None:
    client = FakeClient(
        {
            "meta": {"symbol": "AAPL", "currency": "USD"},
            "dividends": [
                {
                    "ex_date": "2021-08-06",
                    "amount": 0.22,
                    "payment_date": "2021-08-12",
                    "record_date": "2021-08-09",
                    "declaration_date": "2021-07-27",
                    "type": "regular",
                }
            ],
        }
    )
    adapter = TwelveDataAdapter("fake", client=client)
    events = adapter.fetch_dividends("AAPL")
    query = parse_qs(urlparse(client.url).query)
    assert query["adjust"] == ["false"]
    assert len(events) == 1
    assert events[0].effective_date == date(2021, 8, 6)
    assert events[0].amount == Decimal("0.22")
    assert events[0].currency == "USD"
    assert events[0].payment_date == date(2021, 8, 12)


def test_twelve_data_rejects_dividends_without_currency_metadata() -> None:
    adapter = TwelveDataAdapter(
        "fake", client=FakeClient({"dividends": [{"ex_date": "2021-08-06", "amount": 0.22}]})
    )
    with pytest.raises(ProviderError, match="currency metadata"):
        adapter.fetch_dividends("AAPL")
