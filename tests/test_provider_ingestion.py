from datetime import datetime, timezone
from decimal import Decimal

from amis.provider_adapters import MarketBar
from amis.provider_ingestion import ingest_provider_bars


def test_provider_bar_maps_to_validated_observation(monkeypatch) -> None:
    bar = MarketBar(
        "twelvedata", "EUR/USD", "1day", datetime(2026, 12, 21, tzinfo=timezone.utc),
        Decimal("1.1"), Decimal("1.2"), Decimal("1.0"), Decimal("1.15"), Decimal("12"),
        price_adjustment="not_applicable",
    )
    captured = {}

    def fake_ingest(session, batch):
        captured["batch"] = batch
        return "accepted"

    monkeypatch.setattr("amis.provider_ingestion.ingest_observations", fake_ingest)
    result = ingest_provider_bars(
        object(), [bar], asset_class="forex", venue="FX", timeframe="1d", quote_currency="USD"
    )
    assert result == "accepted"
    observation = captured["batch"].observations[0]
    assert observation.source == "twelvedata"
    assert observation.asset_class == "forex"
    assert observation.volume_type == "tick"
    assert observation.price_adjustment == "not_applicable"
    assert observation.observed_at.tzinfo == timezone.utc
