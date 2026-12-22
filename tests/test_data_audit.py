from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from amis.db_base import Base
from amis.data_audit import audit_market_data
from amis.market_models import MarketObservation


def observation(
    *, source: str, symbol: str, observed_at: datetime, ingested_at: datetime
) -> MarketObservation:
    return MarketObservation(
        source=source,
        asset_class="equity",
        venue="NYSE",
        symbol=symbol,
        timeframe="5m",
        quote_currency="USD",
        volume_type="shares",
        price_adjustment="split_adjusted",
        observed_at=observed_at,
        open=Decimal("100"),
        high=Decimal("102"),
        low=Decimal("99"),
        close=Decimal("101"),
        volume=Decimal("1000"),
        quality_score=Decimal("1"),
        quality_flags=[],
        ingested_at=ingested_at,
    )


def test_market_data_audit_reports_provenance_overlaps_and_stale_series() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        session.add_all([
            observation(
                source="source-a",
                symbol="ABC",
                observed_at=now - timedelta(minutes=5),
                ingested_at=now,
            ),
            observation(
                source="source-b",
                symbol="ABC",
                observed_at=now - timedelta(minutes=5),
                ingested_at=now,
            ),
            observation(
                source="source-a",
                symbol="XYZ",
                observed_at=now - timedelta(hours=3),
                ingested_at=now,
            ),
        ])
        session.commit()
        report = audit_market_data(session, now=now)

    assert report["record_count"] == 3
    assert report["instrument_series_count"] == 3
    assert report["source_counts"] == {"source-a": 2, "source-b": 1}
    checks = report["integrity_checks"]
    assert checks["invalid_ohlc_records"] == 0
    assert checks["negative_volume_records"] == 0
    assert checks["future_observation_timestamps"] == 0
    assert checks["latest_stale_series_count"] == 1
    assert checks["cross_source_same_timestamp_overlaps"] == 1
    assert "expected instrument universe" in report["coverage_limitation"]
    engine.dispose()
