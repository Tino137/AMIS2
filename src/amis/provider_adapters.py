from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from .market_schemas import PriceAdjustment


ProviderAssetClass = Literal["equity", "etf", "forex"]


@dataclass(frozen=True)
class MarketBar:
    provider: str
    symbol: str
    interval: str
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None
    price_adjustment: PriceAdjustment = "unknown"


class ProviderError(RuntimeError):
    pass


class JsonHttpClient:
    def __init__(self, timeout_seconds: float = 10.0) -> None:
        if not 0 < timeout_seconds <= 30:
            raise ValueError("timeout must be in (0, 30]")
        self.timeout_seconds = timeout_seconds

    def get(self, url: str) -> Any:
        if not url.startswith("https://"):
            raise ValueError("provider URL must use HTTPS")
        request = urllib.request.Request(
            url,
            headers={"Accept": "application/json", "User-Agent": "AMIS/0.3"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                if response.status != 200:
                    raise ProviderError(f"provider HTTP status {response.status}")
                raw = response.read(5_000_001)
                if len(raw) > 5_000_000:
                    raise ProviderError("provider response exceeded 5 MB")
                return json.loads(raw)
        except urllib.error.HTTPError as exc:
            raise ProviderError(f"provider HTTP status {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ProviderError("provider unavailable or returned invalid JSON") from exc


def _decimal(value: Any, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except Exception as exc:
        raise ProviderError(f"invalid {field} in provider response") from exc
    if not result.is_finite():
        raise ProviderError(f"non-finite {field} in provider response")
    return result


class TwelveDataAdapter:
    """Twelve Data time_series adapter; API key is supplied only at runtime."""

    name = "twelvedata"
    _DAILY_INTERVALS = {"1day", "1week", "1month"}
    _INTRADAY_INTERVALS = {"1min", "5min", "15min", "30min", "1h", "4h"}

    def __init__(self, api_key: str, *, client: JsonHttpClient | None = None) -> None:
        if not api_key:
            raise ValueError("Twelve Data API key is required at runtime")
        self._api_key = api_key
        self._client = client or JsonHttpClient()

    def fetch_bars(
        self,
        symbol: str,
        interval: str = "1day",
        outputsize: int = 500,
        *,
        asset_class: ProviderAssetClass,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[MarketBar]:
        if interval not in self._DAILY_INTERVALS | self._INTRADAY_INTERVALS:
            raise ValueError("unsupported Twelve Data interval")
        if not 1 <= outputsize <= 5000:
            raise ValueError("outputsize must be between 1 and 5000")
        if (start_date is None) != (end_date is None):
            raise ValueError("start_date and end_date must be supplied together")
        if start_date is not None and end_date is not None and start_date > end_date:
            raise ValueError("start_date must not be after end_date")

        adjustment = (\n            "splits"\n            if asset_class in {"equity", "etf"} and interval in self._DAILY_INTERVALS\n            else "none"\n        )
        params: dict[str, str | int] = {
            "symbol": symbol,
            "interval": interval,
            "apikey": self._api_key,
            "format": "JSON",
            "adjust": adjustment,
        }
        if start_date is not None and end_date is not None:
            params["start_date"] = start_date.isoformat()
            params["end_date"] = end_date.isoformat()
            # Do not send outputsize with a bounded date range: it would truncate it.
        else:
            params["outputsize"] = outputsize
        if interval in self._INTRADAY_INTERVALS:
            params["timezone"] = "UTC"

        query = urllib.parse.urlencode(params)
        payload = self._client.get(f"https://api.twelvedata.com/time_series?{query}")
        if not isinstance(payload, dict) or "values" not in payload:
            # Provider error messages can contain account details; do not echo raw payload.
            raise ProviderError("Twelve Data response missing values")
        values = payload["values"]
        if not isinstance(values, list):
            raise ProviderError("Twelve Data values must be an array")
        if start_date is not None and len(values) >= 5000:
            raise ProviderError(
                "historical response reached the 5,000-bar provider cap; split the date range"
            )

        price_adjustment: PriceAdjustment
        if asset_class == "forex":
            price_adjustment = "not_applicable"
        elif interval in self._DAILY_INTERVALS:
            price_adjustment = "split_adjusted"
        else:
            price_adjustment = "raw"

        bars: list[MarketBar] = []
        for row in values:
            if not isinstance(row, dict):
                raise ProviderError("Twelve Data returned malformed bar")
            try:
                raw_timestamp = str(row["datetime"])
                timestamp = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
                if timestamp.tzinfo is None:
                    # Daily values are exchange-session date labels. Intraday requests
                    # explicitly request UTC from Twelve Data above.
                    timestamp = timestamp.replace(tzinfo=timezone.utc)
                bars.append(
                    MarketBar(
                        self.name,
                        symbol,
                        interval,
                        timestamp.astimezone(timezone.utc),
                        _decimal(row["open"], "open"),
                        _decimal(row["high"], "high"),
                        _decimal(row["low"], "low"),
                        _decimal(row["close"], "close"),
                        _decimal(row["volume"], "volume")
                        if row.get("volume") not in (None, "")
                        else None,
                        price_adjustment,
                    )
                )
            except (KeyError, ValueError) as exc:
                raise ProviderError("Twelve Data returned malformed OHLCV data") from exc
        return sorted(bars, key=lambda item: item.timestamp)


class FmpHistoricalAdapter:
    """FMP historical EOD adapter; adjustment semantics remain unknown unless verified."""

    name = "fmp"

    def __init__(self, api_key: str, *, client: JsonHttpClient | None = None) -> None:
        if not api_key:
            raise ValueError("FMP API key is required at runtime")
        self._api_key = api_key
        self._client = client or JsonHttpClient()

    def fetch_bars(self, symbol: str) -> list[MarketBar]:
        query = urllib.parse.urlencode({"apikey": self._api_key})
        payload = self._client.get(
            f"https://financialmodelingprep.com/stable/historical-price-eod/full?"
            f"symbol={urllib.parse.quote(symbol)}&{query}"
        )
        if not isinstance(payload, list):
            raise ProviderError("FMP response must be an array")
        bars: list[MarketBar] = []
        for row in payload:
            if not isinstance(row, dict):
                raise ProviderError("FMP returned malformed bar")
            try:
                timestamp = datetime.fromisoformat(str(row["date"]).replace("Z", "+00:00"))
                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(tzinfo=timezone.utc)
                bars.append(
                    MarketBar(
                        self.name,
                        symbol,
                        "1day",
                        timestamp.astimezone(timezone.utc),
                        _decimal(row["open"], "open"),
                        _decimal(row["high"], "high"),
                        _decimal(row["low"], "low"),
                        _decimal(row["close"], "close"),
                        _decimal(row["volume"], "volume")
                        if row.get("volume") is not None
                        else None,
                    )
                )
            except (KeyError, ValueError) as exc:
                raise ProviderError("FMP returned malformed historical OHLCV data") from exc
        return sorted(bars, key=lambda item: item.timestamp)
