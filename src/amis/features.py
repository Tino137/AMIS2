from __future__ import annotations

from collections.abc import Sequence
from datetime import timezone
from decimal import Decimal
from math import sqrt
from statistics import pstdev

from .market_models import MarketObservation


_BARS_PER_YEAR: dict[str, dict[str, int]] = {
    "equity": {
        "1m": 98280,
        "5m": 19656,
        "15m": 6552,
        "30m": 3276,
        "1h": 1638,
        "4h": 410,
        "1d": 252,
        "1w": 52,
        "1mo": 12,
    },
    "etf": {
        "1m": 98280,
        "5m": 19656,
        "15m": 6552,
        "30m": 3276,
        "1h": 1638,
        "4h": 410,
        "1d": 252,
        "1w": 52,
        "1mo": 12,
    },
    "index": {
        "1m": 98280,
        "5m": 19656,
        "15m": 6552,
        "30m": 3276,
        "1h": 1638,
        "4h": 410,
        "1d": 252,
        "1w": 52,
        "1mo": 12,
    },
    "forex": {
        "1m": 362880,
        "5m": 72576,
        "15m": 24192,
        "30m": 12096,
        "1h": 6048,
        "4h": 1512,
        "1d": 252,
        "1w": 52,
        "1mo": 12,
    },
    "crypto": {
        "1m": 525600,
        "5m": 105120,
        "15m": 35040,
        "30m": 17520,
        "1h": 8760,
        "4h": 2190,
        "1d": 365,
        "1w": 52,
        "1mo": 12,
    },
    "future": {
        "1m": 347760,
        "5m": 69552,
        "15m": 23184,
        "30m": 11592,
        "1h": 5796,
        "4h": 1449,
        "1d": 252,
        "1w": 52,
        "1mo": 12,
    },
    "commodity": {
        "1m": 347760,
        "5m": 69552,
        "15m": 23184,
        "30m": 11592,
        "1h": 5796,
        "4h": 1449,
        "1d": 252,
        "1w": 52,
        "1mo": 12,
    },
}

_HIGH_VOLATILITY_THRESHOLDS = {
    "equity": Decimal("0.40"),
    "etf": Decimal("0.40"),
    "index": Decimal("0.35"),
    "forex": Decimal("0.20"),
    "crypto": Decimal("1.00"),
    "future": Decimal("0.40"),
    "commodity": Decimal("0.60"),
}


def _average_true_range(rows: Sequence[MarketObservation], period: int = 14) -> Decimal | None:
    if len(rows) < period:
        return None
    ordered = sorted(rows, key=lambda row: row.observed_at)
    true_ranges: list[Decimal] = []
    for index, row in enumerate(ordered):
        previous_close = Decimal(ordered[index - 1].close) if index else Decimal(row.open)
        high = Decimal(row.high)
        low = Decimal(row.low)
        true_ranges.append(
            max(high - low, abs(high - previous_close), abs(low - previous_close))
        )
    return sum(true_ranges[-period:], Decimal(0)) / Decimal(period)


def calculate_features(rows: Sequence[MarketObservation]) -> dict[str, object]:
    if not rows:
        raise ValueError("at least one observation is required")
    ordered = sorted(rows, key=lambda row: row.observed_at)
    identity = (
        ordered[0].asset_class,
        ordered[0].venue,
        ordered[0].symbol,
        ordered[0].timeframe,
        ordered[0].quote_currency,
        ordered[0].volume_type,
        ordered[0].price_adjustment,
    )
    if any(
        (
            row.asset_class,
            row.venue,
            row.symbol,
            row.timeframe,
            row.quote_currency,
            row.volume_type,
            row.price_adjustment,
        )
        != identity
        for row in ordered
    ):
        raise ValueError("feature calculation cannot mix instruments, venues or timeframes")

    closes = [Decimal(row.close) for row in ordered]
    volumes = [Decimal(row.volume) for row in ordered]
    returns = [(closes[i] / closes[i - 1]) - Decimal(1) for i in range(1, len(closes))]
    if ordered[0].volume_type == "none":
        avg_volume = Decimal(0)
        volume_change = None
    else:
        avg_volume = sum(volumes, Decimal(0)) / Decimal(len(volumes))
        volume_change = (
            None
            if len(volumes) < 2 or volumes[-2] == 0
            else volumes[-1] / volumes[-2] - Decimal(1)
        )

    return_1 = returns[-1] if returns else None
    return_5 = closes[-1] / closes[-6] - Decimal(1) if len(closes) >= 6 else None
    volatility = (
        Decimal(str(pstdev([float(value) for value in returns]))) if len(returns) >= 2 else None
    )
    bars_per_year = _BARS_PER_YEAR[ordered[-1].asset_class][ordered[-1].timeframe]
    annualized_volatility = (
        Decimal(str(float(volatility) * sqrt(bars_per_year))) if volatility is not None else None
    )
    momentum_z = (
        return_5 / (volatility * Decimal(str(sqrt(5))))
        if return_5 is not None and volatility is not None and volatility > 0
        else None
    )
    atr_14 = _average_true_range(ordered, period=14)

    trend = "unknown"
    if len(closes) >= 3:
        if closes[-1] > closes[0]:
            trend = "uptrend"
        elif closes[-1] < closes[0]:
            trend = "downtrend"
        else:
            trend = "flat"

    quality = sum((Decimal(row.quality_score) for row in ordered), Decimal(0)) / Decimal(
        len(ordered)
    )
    last_observed_at = ordered[-1].observed_at
    if last_observed_at.tzinfo is None:
        # SQLite drops tzinfo; ingestion has already normalized timestamps to UTC.
        last_observed_at = last_observed_at.replace(tzinfo=timezone.utc)
    flags = sorted({flag for row in ordered for flag in (row.quality_flags or [])})
    regime = classify_regime(
        trend=trend,
        quality=quality,
        annualized_volatility=annualized_volatility,
        asset_class=ordered[-1].asset_class,
        observation_count=len(ordered),
    )
    return {
        "symbol": ordered[-1].symbol,
        "asset_class": ordered[-1].asset_class,
        "venue": ordered[-1].venue,
        "timeframe": ordered[-1].timeframe,
        "quote_currency": ordered[-1].quote_currency,
        "volume_type": ordered[-1].volume_type,
        "price_adjustment": ordered[-1].price_adjustment,
        "count": len(ordered),
        "last_observed_at": last_observed_at,
        "last_close": closes[-1],
        "return_1": return_1,
        "return_5": return_5,
        "volatility": volatility,
        "annualized_volatility": annualized_volatility,
        "momentum_z": momentum_z,
        "atr_14": atr_14,
        "average_volume": avg_volume,
        "volume_change": volume_change,
        "trend": trend,
        "regime": regime,
        "data_quality_score": quality,
        "quality_flags": flags,
    }


def classify_regime(
    *,
    trend: str,
    quality: Decimal,
    annualized_volatility: Decimal | None,
    asset_class: str,
    observation_count: int,
) -> str:
    if quality < Decimal("0.90") or observation_count < 3 or annualized_volatility is None:
        return "unknown"
    threshold = _HIGH_VOLATILITY_THRESHOLDS[asset_class]
    if annualized_volatility >= threshold:
        return "high_volatility"
    if trend in {"uptrend", "downtrend"}:
        return "trending"
    return "range_bound"
