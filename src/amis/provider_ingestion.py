from __future__ import annotations

from decimal import Decimal
from typing import Literal

from sqlalchemy.orm import Session

from .market_schemas import ObservationBatch, ObservationIngestResponse, ObservationInput
from .market_service import ingest_observations
from .provider_adapters import MarketBar

ProviderAssetClass = Literal["equity", "etf", "forex"]


def ingest_provider_bars(
    session: Session,
    bars: list[MarketBar],
    *,
    asset_class: ProviderAssetClass,
    venue: str,
    timeframe: str,
    quote_currency: str,
) -> ObservationIngestResponse:
    """Normalize provider bars into AMIS validation, quality and persistence path."""
    observations: list[ObservationInput] = []
    for bar in bars:
        volume_type: Literal["shares", "tick", "none"]
        if asset_class == "forex":
            volume_type = "tick" if bar.volume is not None else "none"
        else:
            volume_type = "shares" if bar.volume is not None else "none"
        observations.append(
            ObservationInput(
                source=bar.provider,
                asset_class=asset_class,
                venue=venue,
                symbol=bar.symbol,
                timeframe=timeframe,
                quote_currency=quote_currency,
                volume_type=volume_type,
                price_adjustment=bar.price_adjustment,
                observed_at=bar.timestamp,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.volume if bar.volume is not None else Decimal("0"),
            )
        )
    return ingest_observations(session, ObservationBatch(observations=observations))
