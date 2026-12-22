from __future__ import annotations

import csv
import json
import logging
import urllib.error
import urllib.request
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol, cast

from .market_schemas import AssetClass, ObservationInput, PriceAdjustment, VolumeType

logger = logging.getLogger(__name__)

_DEFAULT_VOLUME_TYPE: dict[AssetClass, VolumeType] = {
    "equity": "shares",
    "etf": "shares",
    "forex": "tick",
    "crypto": "base",
    "future": "contracts",
    "index": "none",
    "commodity": "units",
}


class MarketDataProvider(Protocol):
    """Provider-neutral market data source contract."""

    name: str

    def fetch(self, symbol: str) -> list[ObservationInput]: ...


class CsvMarketDataProvider:
    """Reads OHLCV rows and optional instrument dimensions from a local CSV."""

    def __init__(
        self,
        path: str | Path,
        asset_class: AssetClass,
        name: str = "csv",
        venue: str = "UNKNOWN",
        timeframe: str = "1d",
        quote_currency: str | None = None,
        volume_type: VolumeType | None = None,
    ) -> None:
        self.path = Path(path)
        self.name = name
        self.asset_class = asset_class
        self.venue = venue
        self.timeframe = timeframe
        self.quote_currency = quote_currency
        self.volume_type = volume_type or _DEFAULT_VOLUME_TYPE[asset_class]

    def fetch(self, symbol: str) -> list[ObservationInput]:
        if not self.path.is_file():
            raise FileNotFoundError("market data CSV not found")
        records: list[ObservationInput] = []
        with self.path.open("r", newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            required = {"timestamp", "symbol", "open", "high", "low", "close", "volume"}
            if not reader.fieldnames or not required.issubset(reader.fieldnames):
                raise ValueError("CSV must contain timestamp,symbol,open,high,low,close,volume")
            for line_number, row in enumerate(reader, start=2):
                if row["symbol"].strip() != symbol:
                    continue
                try:
                    asset_class = cast(AssetClass, (row.get("asset_class") or self.asset_class).strip().lower())
                    venue = (row.get("venue") or self.venue).strip().upper()
                    timeframe = (row.get("timeframe") or self.timeframe).strip()
                    volume_type = cast(VolumeType, (row.get("volume_type") or self.volume_type).strip().lower())
                    quote_currency = (
                        row.get("quote_currency") or self.quote_currency
                    )
                    expiry_raw = row.get("expiry_date")
                    multiplier_raw = row.get("contract_multiplier")
                    records.append(
                        ObservationInput(
                            source=self.name,
                            asset_class=asset_class,
                            venue=venue,
                            symbol=symbol,
                            timeframe=timeframe,
                            quote_currency=quote_currency,
                            volume_type=volume_type,
                            price_adjustment=cast(
                                PriceAdjustment, (row.get("price_adjustment") or "unknown").strip().lower()
                            ),
                            expiry_date=date.fromisoformat(expiry_raw) if expiry_raw else None,
                            contract_multiplier=Decimal(multiplier_raw) if multiplier_raw else None,
                            observed_at=datetime.fromisoformat(
                                row["timestamp"].replace("Z", "+00:00")
                            ),
                            open=Decimal(row["open"]),
                            high=Decimal(row["high"]),
                            low=Decimal(row["low"]),
                            close=Decimal(row["close"]),
                            volume=Decimal(row["volume"]),
                        )
                    )
                except (ValueError, InvalidOperation, KeyError) as exc:
                    raise ValueError(f"invalid CSV record at line {line_number}") from exc
        return records


class JsonRestMarketDataProvider:
    """Fetches JSON from an explicitly configured HTTPS endpoint; never logs credentials."""

    def __init__(
        self,
        endpoint: str,
        asset_class: AssetClass,
        token: str | None = None,
        name: str = "rest",
        timeout_seconds: float = 5.0,
        venue: str = "UNKNOWN",
        timeframe: str = "1d",
        quote_currency: str | None = None,
        volume_type: VolumeType | None = None,
    ) -> None:
        if not endpoint.lower().startswith("https://"):
            raise ValueError("market data endpoint must use HTTPS")
        if not 0 < timeout_seconds <= 30:
            raise ValueError("timeout_seconds must be in (0, 30]")
        if asset_class not in _DEFAULT_VOLUME_TYPE:
            raise ValueError("unsupported asset_class")
        self.endpoint = endpoint
        self.token = token
        self.name = name
        self.timeout_seconds = timeout_seconds
        self.asset_class = asset_class
        self.venue = venue
        self.timeframe = timeframe
        self.quote_currency = quote_currency
        self.volume_type = volume_type or _DEFAULT_VOLUME_TYPE[asset_class]

    def fetch(self, symbol: str) -> list[ObservationInput]:
        from urllib.parse import urlencode

        url = f"{self.endpoint}{'&' if '?' in self.endpoint else '?'}{urlencode({'symbol': symbol})}"
        headers = {"Accept": "application/json", "User-Agent": "AMIS/0.3"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                if response.status != 200:
                    raise RuntimeError(f"market data provider returned HTTP {response.status}")
                payload: Any = json.loads(response.read(5_000_001))
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise RuntimeError("market data provider rate limit reached") from exc
            raise RuntimeError(f"market data provider returned HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            logger.warning("market data provider request failed", extra={"provider": self.name})
            raise RuntimeError("market data provider unavailable or returned invalid JSON") from exc
        if not isinstance(payload, list) or len(payload) > 5000:
            raise ValueError("provider response must be a JSON array of at most 5000 records")
        results = []
        for index, item in enumerate(payload):
            if not isinstance(item, dict):
                raise ValueError(f"provider returned a non-object record at index {index}")
            try:
                expiry_raw = item.get("expiry_date")
                multiplier_raw = item.get("contract_multiplier")
                results.append(
                    ObservationInput(
                        source=self.name,
                        asset_class=cast(AssetClass, item.get("asset_class", self.asset_class)),
                        venue=item.get("venue", self.venue),
                        symbol=symbol,
                        timeframe=item.get("timeframe", self.timeframe),
                        quote_currency=item.get("quote_currency", self.quote_currency),
                        volume_type=cast(VolumeType, item.get("volume_type", self.volume_type)),
                        price_adjustment=cast(PriceAdjustment, item.get("price_adjustment", "unknown")),
                        expiry_date=date.fromisoformat(expiry_raw) if expiry_raw else None,
                        contract_multiplier=(
                            Decimal(str(multiplier_raw)) if multiplier_raw is not None else None
                        ),
                        observed_at=item["timestamp"],
                        open=item["open"],
                        high=item["high"],
                        low=item["low"],
                        close=item["close"],
                        volume=item["volume"],
                    )
                )
            except (KeyError, ValueError, TypeError, InvalidOperation) as exc:
                raise ValueError(f"provider returned an invalid OHLCV record at index {index}") from exc
        return results
