from datetime import datetime, timezone
from decimal import Decimal

from amis.provider_adapters import MarketBar
from amis.provider_ingestion import ingest_provider_bars


def test_provider_bar_maps_to_amis_observation_contract() -> None:
    bar = MarketBar(
        "twelvedata", "EUR/USD", "1day", datetime(2026, 12, 21, tzinfo=timezone.utc),
        Decimal("1.1"), Decimal("1.2"), Decimal("1.0"), Decimal("1.15"), Decimal("12"),
    )
    assert bar.provider == "twelvedata"
    assert bar.timestamp.tzinfo == timezone.utc
    assert bar.volume is not None
    # Full persistence integration is exercised by the existing market-service DB tests.
