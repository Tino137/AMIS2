from __future__ import annotations

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .features import calculate_features
from .market_models import DiscoveryCandidate, MarketObservation
from .market_quality import observation_is_fresh
from .market_schemas import ObservationInput
from .strategy_rules import build_momentum_trade_plan


def discover_candidates(
    session: Session,
    symbol: str,
    asset_class: str,
    venue: str = "UNKNOWN",
    timeframe: str = "1d",
    min_quality: Decimal = Decimal("0.90"),
    target_annualized_volatility: Decimal = Decimal("0.12"),
    min_volatility_scale: Decimal = Decimal("0.25"),
    max_position_exposure_fraction: Decimal = Decimal("0.20"),
    now: datetime | None = None,
) -> list[DiscoveryCandidate]:
    rows = list(
        session.scalars(
            select(MarketObservation)
            .where(
                MarketObservation.symbol == symbol,
                MarketObservation.asset_class == asset_class,
                MarketObservation.venue == venue,
                MarketObservation.timeframe == timeframe,
            )
            .order_by(MarketObservation.observed_at.desc())
            .limit(5000)
        )
    )
    if not rows:
        return []
    rows.reverse()
    latest = rows[-1]
    freshness_probe = ObservationInput(
        source=latest.source,
        asset_class=latest.asset_class,
        venue=latest.venue,
        symbol=latest.symbol,
        timeframe=latest.timeframe,
        quote_currency=latest.quote_currency,
        volume_type=latest.volume_type,
        expiry_date=latest.expiry_date,
        contract_multiplier=latest.contract_multiplier,
        observed_at=latest.observed_at,
        open=latest.open,
        high=latest.high,
        low=latest.low,
        close=latest.close,
        volume=latest.volume,
    )
    if not observation_is_fresh(freshness_probe, now=now):
        return []
    features = calculate_features(rows)
    quality = Decimal(str(features["data_quality_score"]))
    if quality < min_quality:
        return []
    trade_plan = build_momentum_trade_plan(
        features,
        target_annualized_volatility=target_annualized_volatility,
        min_volatility_scale=min_volatility_scale,
        max_position_exposure_fraction=max_position_exposure_fraction,
    )
    if trade_plan is None:
        return []

    direction = str(trade_plan["direction"])
    strategy_id = "momentum_breakout_atr_v2"
    momentum_z = Decimal(str(trade_plan["momentum_z"]))
    score = min(Decimal(1), abs(momentum_z) / Decimal(3)).quantize(Decimal("0.000001"))
    decision = "CANDIDATE" if score >= Decimal("0.60") and quality >= min_quality else "NO_ACTION"
    last_observed_at = features["last_observed_at"]
    if not isinstance(last_observed_at, datetime):
        raise TypeError("last_observed_at must be a datetime")
    evidence: dict[str, Any] = {
        "asset_class": asset_class,
        "venue": venue,
        "timeframe": timeframe,
        "return_5": None if features["return_5"] is None else str(features["return_5"]),
        "momentum_z": str(momentum_z),
        "volume_change": (
            None if features["volume_change"] is None else str(features["volume_change"])
        ),
        "volume_type": features["volume_type"],
        "trend": features["trend"],
        "regime": features["regime"],
        "atr_14": str(features["atr_14"]),
        "annualized_volatility": str(features["annualized_volatility"]),
        "data_quality_score": str(quality),
        "last_observed_at": last_observed_at.isoformat(),
        "trade_plan": trade_plan,
        "execution_enabled": False,
    }
    fingerprint = hashlib.sha256(
        json.dumps(
            [
                asset_class,
                venue,
                symbol,
                timeframe,
                strategy_id,
                direction,
                evidence["last_observed_at"],
            ],
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    existing = session.scalar(
        select(DiscoveryCandidate).where(DiscoveryCandidate.fingerprint == fingerprint)
    )
    if existing:
        return [existing]
    candidate = DiscoveryCandidate(
        fingerprint=fingerprint,
        asset_class=asset_class,
        venue=venue,
        symbol=symbol,
        timeframe=timeframe,
        strategy_id=strategy_id,
        direction=direction,
        regime=str(features["regime"]),
        score=score,
        evidence=evidence,
        decision=decision,
    )
    session.add(candidate)
    session.commit()
    session.refresh(candidate)
    return [candidate]
