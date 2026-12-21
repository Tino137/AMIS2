from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from statistics import pstdev

from .market_models import MarketObservation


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
    )
    if any(
        (
            row.asset_class,
            row.venue,
            row.symbol,
            row.timeframe,
            row.quote_currency,
            row.volume_type,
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
    flags = sorted({flag for row in ordered for flag in (row.quality_flags or [])})
    return {
        "symbol": ordered[-1].symbol,
        "asset_class": ordered[-1].asset_class,
        "venue": ordered[-1].venue,
        "timeframe": ordered[-1].timeframe,
        "quote_currency": ordered[-1].quote_currency,
        "volume_type": ordered[-1].volume_type,
        "count": len(ordered),
        "last_observed_at": ordered[-1].observed_at,
        "last_close": closes[-1],
        "return_1": return_1,
        "return_5": return_5,
        "volatility": volatility,
        "average_volume": avg_volume,
        "volume_change": volume_change,
        "trend": trend,
        "regime": classify_regime(returns, trend, quality),
        "data_quality_score": quality,
        "quality_flags": flags,
    }


def classify_regime(returns: Sequence[Decimal], trend: str, quality: Decimal) -> str:
    if quality < Decimal("0.90") or len(returns) < 2:
        return "unknown"
    volatility = Decimal(str(pstdev([float(value) for value in returns])))
    if volatility >= Decimal("0.05"):
        return "high_volatility"
    if trend in {"uptrend", "downtrend"}:
        return "trending"
    return "range_bound"
