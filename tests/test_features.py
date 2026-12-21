from datetime import datetime, timedelta, timezone
from decimal import Decimal

from amis.features import calculate_features
from amis.market_models import MarketObservation


def _observations(timeframe: str) -> list[MarketObservation]:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    rows = []
    interval = timedelta(minutes=5) if timeframe == "5m" else timedelta(days=1)
    for index in range(20):
        close = Decimal("100") + Decimal(index)
        rows.append(
            MarketObservation(
                id=f"{timeframe}-{index}",
                source="feature-test",
                asset_class="equity",
                venue="TEST",
                symbol="FEATURE-TEST",
                timeframe=timeframe,
                quote_currency="USD",
                volume_type="shares",
                observed_at=now - interval * (20 - index),
                open=close,
                high=close + Decimal("1"),
                low=close - Decimal("1"),
                close=close,
                volume=Decimal("1000"),
                quality_score=Decimal("1"),
                quality_flags=[],
            )
        )
    return rows


def test_annualized_volatility_uses_asset_timeframe_schedule() -> None:
    five_minute = calculate_features(_observations("5m"))
    daily = calculate_features(_observations("1d"))
    assert five_minute["annualized_volatility"] > daily["annualized_volatility"]
    assert five_minute["atr_14"] is not None
    assert five_minute["momentum_z"] is not None
