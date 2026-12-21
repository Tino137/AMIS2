from __future__ import annotations

from decimal import Decimal
from typing import Any

from .portfolio_risk import volatility_scale


def build_momentum_trade_plan(
    features: dict[str, object],
    *,
    target_annualized_volatility: Decimal = Decimal("0.12"),
    min_volatility_scale: Decimal = Decimal("0.25"),
    max_position_exposure_fraction: Decimal = Decimal("0.20"),
    max_holding_bars: int = 20,
    momentum_z_threshold: Decimal = Decimal("1.0"),
    atr_stop_multiple: Decimal = Decimal("2.0"),
    atr_take_profit_multiple: Decimal = Decimal("3.0"),
) -> dict[str, Any] | None:
    quality = Decimal(str(features["data_quality_score"]))
    if quality < Decimal("0.90") or features["regime"] != "trending":
        return None

    momentum_z_raw = features["momentum_z"]
    atr_raw = features["atr_14"]
    annualized_volatility_raw = features["annualized_volatility"]
    entry_raw = features["last_close"]
    if any(value is None for value in (momentum_z_raw, atr_raw, annualized_volatility_raw)):
        return None

    momentum_z = Decimal(str(momentum_z_raw))
    atr = Decimal(str(atr_raw))
    realized_volatility = Decimal(str(annualized_volatility_raw))
    entry = Decimal(str(entry_raw))
    trend = str(features["trend"])

    if momentum_z >= momentum_z_threshold and trend == "uptrend":
        direction = "LONG"
    elif momentum_z <= -momentum_z_threshold and trend == "downtrend":
        direction = "SHORT"
    else:
        return None
    if atr <= 0 or entry <= 0 or realized_volatility <= 0:
        return None

    stop_distance = atr * atr_stop_multiple
    take_profit_distance = atr * atr_take_profit_multiple
    if direction == "LONG":
        invalidation_price = entry - stop_distance
        take_profit_price = entry + take_profit_distance
    else:
        invalidation_price = entry + stop_distance
        take_profit_price = entry - take_profit_distance
    if invalidation_price <= 0 or take_profit_price <= 0:
        return None

    scale = volatility_scale(
        target_annualized_volatility,
        realized_volatility,
        min_scale=min_volatility_scale,
        max_scale=Decimal(1),
    )
    return {
        "direction": direction,
        "entry_rule": (
            "Enter at the next bar open after a confirmed close; do not assume a fill at the signal close."
        ),
        "entry_reference_price": str(entry),
        "invalidation_rule": (
            "Exit if price reaches the 2x ATR stop; recalculate the absolute stop from actual fill price."
        ),
        "invalidation_price_reference": str(invalidation_price),
        "take_profit_rule": (
            "Exit at 3x ATR from actual fill price; use stop-first handling if both levels trade in one OHLC bar."
        ),
        "take_profit_price_reference": str(take_profit_price),
        "stop_distance": str(stop_distance),
        "take_profit_distance": str(take_profit_distance),
        "risk_reward_ratio": str(take_profit_distance / stop_distance),
        "time_stop_bars": max_holding_bars,
        "momentum_z": str(momentum_z),
        "atr_14": str(atr),
        "realized_annualized_volatility": str(realized_volatility),
        "volatility_scale": str(scale),
        "max_position_exposure_fraction": str(max_position_exposure_fraction),
        "execution_mode": "paper_only",
    }
