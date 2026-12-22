from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from amis.api import app
from amis.db import SessionLocal
from amis.market_models import MarketObservation

API_HEADERS = {"X-AMIS-API-Key": "test-api-key-1234567890"}


def bars(symbol: str = "TEST-USD", count: int = 8) -> list[dict[str, object]]:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    result = []
    for index in range(count):
        price = Decimal("100") + Decimal(index * 2)
        result.append(
            {
                "source": "unit-test",
                "asset_class": "equity",
                "venue": "TEST",
                "symbol": symbol,
                "timeframe": "5m",
                "quote_currency": "USD",
                "volume_type": "shares",
                "price_adjustment": "split_adjusted",
                "observed_at": (now - timedelta(minutes=(count - index) * 5)).isoformat(),
                "open": str(price),
                "high": str(price + Decimal("1")),
                "low": str(price - Decimal("1")),
                "close": str(price),
                "volume": str(100 + index * 100),
            }
        )
    return result


def test_market_ingest_features_and_discovery_workflow() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/v1/market/observations", json={"observations": bars(count=20)}, headers=API_HEADERS
        )
        assert response.status_code == 200, response.text
        assert response.json()["accepted"] == 20
        features = client.get("/v1/market/TEST-USD/features?asset_class=equity&venue=TEST&timeframe=5m", headers=API_HEADERS)
        assert features.status_code == 200, features.text
        assert features.json()["asset_class"] == "equity"
        assert features.json()["venue"] == "TEST"
        assert features.json()["timeframe"] == "5m"
        feature_timestamp = datetime.fromisoformat(features.json()["last_observed_at"].replace("Z", "+00:00"))
        assert feature_timestamp.tzinfo is not None
        assert features.json()["atr_14"] is not None
        assert features.json()["annualized_volatility"] is not None
        assert features.json()["momentum_z"] is not None
        assert features.json()["trend"] == "uptrend"
        assert features.json()["regime"] == "trending"
        assert Decimal(features.json()["return_5"]) > Decimal("0")
        discovery = client.post("/v1/discovery/TEST-USD?asset_class=equity&venue=TEST&timeframe=5m", headers=API_HEADERS)
        assert discovery.status_code == 200, discovery.text
        assert len(discovery.json()) == 1
        candidate = discovery.json()[0]
        assert candidate["asset_class"] == "equity"
        assert candidate["venue"] == "TEST"
        assert candidate["timeframe"] == "5m"
        assert candidate["direction"] == "LONG"
        assert candidate["decision"] in {"CANDIDATE", "NO_ACTION"}
        assert candidate["evidence"]["execution_enabled"] is False
        assert candidate["evidence"]["trade_plan"]["risk_reward_ratio"] == "1.5"
        assert candidate["evidence"]["trade_plan"]["time_stop_bars"] == 20
        repeated = client.post("/v1/discovery/TEST-USD?asset_class=equity&venue=TEST&timeframe=5m", headers=API_HEADERS)
        assert repeated.status_code == 200
        assert repeated.json()[0]["id"] == candidate["id"]


def test_ingestion_is_idempotent_for_duplicate_bars() -> None:
    observations = bars(symbol="DUP-USD", count=1)
    with TestClient(app) as client:
        first = client.post(
            "/v1/market/observations", json={"observations": observations}, headers=API_HEADERS
        )
        second = client.post(
            "/v1/market/observations", json={"observations": observations}, headers=API_HEADERS
        )
    assert first.status_code == second.status_code == 200
    assert first.json()["accepted"] == 1
    assert second.json()["duplicates"] == 1
    with SessionLocal() as session:
        count = len(
            list(
                session.scalars(
                    select(MarketObservation).where(MarketObservation.symbol == "DUP-USD")
                )
            )
        )
    assert count == 1


def test_future_timestamp_is_rejected_without_persistence() -> None:
    item = bars(symbol="FUTURE-USD", count=1)[0]
    item["observed_at"] = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    with TestClient(app) as client:
        response = client.post(
            "/v1/market/observations", json={"observations": [item]}, headers=API_HEADERS
        )
    assert response.status_code == 200
    assert response.json()["rejected_quality"] == 1
    with SessionLocal() as session:
        assert (
            session.scalar(
                select(MarketObservation.id).where(MarketObservation.symbol == "FUTURE-USD")
            )
            is None
        )


def test_market_ingestion_requires_authentication() -> None:
    with TestClient(app) as client:
        response = client.post("/v1/market/observations", json={"observations": bars(count=1)})
    assert response.status_code == 401


def test_bad_ohlc_is_rejected() -> None:
    item = bars(count=1)[0]
    item["high"] = "1"
    with TestClient(app) as client:
        response = client.post(
            "/v1/market/observations", json={"observations": [item]}, headers=API_HEADERS
        )
    assert response.status_code == 422


def test_features_not_found_is_404() -> None:
    with TestClient(app) as client:
        response = client.get("/v1/market/UNKNOWN/features?asset_class=equity&venue=TEST&timeframe=5m", headers=API_HEADERS)
    assert response.status_code == 404


def test_provider_requires_https() -> None:
    from amis.market_data import JsonRestMarketDataProvider
    import pytest

    with pytest.raises(ValueError, match="HTTPS"):
        JsonRestMarketDataProvider("http://example.invalid/data", asset_class="equity")


def test_csv_provider_reads_real_csv(tmp_path) -> None:
    from amis.market_data import CsvMarketDataProvider

    csv_path = tmp_path / "market.csv"
    csv_path.write_text(
        "timestamp,symbol,open,high,low,close,volume,price_adjustment\n2026-10-08T06:00:00Z,CSV-USD,10,12,9,11,20,split_adjusted\n",
        encoding="utf-8",
    )
    records = CsvMarketDataProvider(csv_path, asset_class="equity", quote_currency="USD").fetch("CSV-USD")
    assert len(records) == 1
    assert records[0].symbol == "CSV-USD"
    assert records[0].close == Decimal("11")
    assert records[0].asset_class == "equity"
    assert records[0].volume_type == "shares"
    assert records[0].price_adjustment == "split_adjusted"


def test_csv_provider_rejects_missing_columns(tmp_path) -> None:
    from amis.market_data import CsvMarketDataProvider
    import pytest

    csv_path = tmp_path / "invalid.csv"
    csv_path.write_text("timestamp,symbol,close\n", encoding="utf-8")
    with pytest.raises(ValueError, match="must contain"):
        CsvMarketDataProvider(csv_path, asset_class="equity", quote_currency="USD").fetch("CSV-USD")


def test_rest_provider_rejects_invalid_response_record(monkeypatch) -> None:
    import json
    import pytest
    from amis.market_data import JsonRestMarketDataProvider

    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, limit: int) -> bytes:
            return json.dumps([{"timestamp": "2026-10-08T06:00:00Z", "close": "1"}]).encode()

    monkeypatch.setattr("urllib.request.urlopen", lambda *args, **kwargs: FakeResponse())
    provider = JsonRestMarketDataProvider("https://feed.example.test/ohlcv", asset_class="equity", quote_currency="USD")
    with pytest.raises(ValueError, match="invalid OHLCV"):
        provider.fetch("TEST-USD")



def test_forex_without_centralized_volume_is_not_penalized() -> None:
    from amis.market_quality import assess_observation
    from amis.market_schemas import ObservationInput

    now = datetime.now(timezone.utc).replace(microsecond=0)
    item = ObservationInput(
        source="fx-test",
        asset_class="forex",
        venue="OTC",
        symbol="EUR/USD",
        timeframe="1h",
        quote_currency="USD",
        volume_type="none",
        observed_at=now,
        open="1.08",
        high="1.09",
        low="1.07",
        close="1.085",
        volume="0",
    )
    quality = assess_observation(item, now=now)
    assert quality.score == Decimal("1.000000")
    assert "zero_volume" not in quality.flags


def test_forex_rejects_equity_share_volume_semantics() -> None:
    import pytest
    from amis.market_schemas import ObservationInput

    with pytest.raises(ValueError, match="forex volume_type"):
        ObservationInput(
            source="fx-test",
            asset_class="forex",
            venue="OTC",
            symbol="EUR/USD",
            timeframe="1h",
            quote_currency="USD",
            volume_type="shares",
            observed_at=datetime.now(timezone.utc),
            open="1.08",
            high="1.09",
            low="1.07",
            close="1.085",
            volume="100",
        )


def test_futures_require_expiry_and_contract_multiplier() -> None:
    import pytest
    from amis.market_schemas import ObservationInput

    with pytest.raises(ValueError, match="expiry_date and contract_multiplier"):
        ObservationInput(
            source="futures-test",
            asset_class="future",
            venue="CME",
            symbol="ESH27",
            timeframe="1m",
            quote_currency="USD",
            volume_type="contracts",
            observed_at=datetime.now(timezone.utc),
            open="6000",
            high="6001",
            low="5999",
            close="6000.5",
            volume="100",
        )


def test_asset_class_is_part_of_market_observation_identity() -> None:
    equity = bars(symbol="SHARED-SYMBOL", count=1)[0]
    forex = dict(equity)
    forex["asset_class"] = "forex"
    forex["volume_type"] = "none"
    forex["price_adjustment"] = "not_applicable"
    forex["volume"] = "0"
    with TestClient(app) as client:
        response = client.post(
            "/v1/market/observations",
            json={"observations": [equity, forex]},
            headers=API_HEADERS,
        )
    assert response.status_code == 200, response.text
    assert response.json()["accepted"] == 2
    assert response.json()["duplicates"] == 0


def test_stale_latest_bar_cannot_generate_actionable_discovery() -> None:
    observations = bars(symbol="STALE-USD", count=20)
    stale_shift = timedelta(hours=3)
    for item in observations:
        item["observed_at"] = (
            datetime.fromisoformat(str(item["observed_at"])) - stale_shift
        ).isoformat()
    with TestClient(app) as client:
        ingest = client.post(
            "/v1/market/observations",
            json={"observations": observations},
            headers=API_HEADERS,
        )
        assert ingest.status_code == 200, ingest.text
        assert ingest.json()["accepted"] == 20
        discovery = client.post(
            "/v1/discovery/STALE-USD?asset_class=equity&venue=TEST&timeframe=5m",
            headers=API_HEADERS,
        )
        assert discovery.status_code == 200, discovery.text
        assert discovery.json() == []


def test_market_observation_records_ingestion_timestamp() -> None:
    item = bars(symbol="PROVENANCE-USD", count=1)[0]
    with TestClient(app) as client:
        response = client.post(
            "/v1/market/observations",
            json={"observations": [item]},
            headers=API_HEADERS,
        )
        assert response.status_code == 200, response.text
    with SessionLocal() as session:
        record = session.scalar(
            select(MarketObservation).where(MarketObservation.symbol == "PROVENANCE-USD")
        )
        assert record is not None
        assert record.ingested_at is not None
        assert record.ingested_at.replace(tzinfo=timezone.utc) >= record.observed_at.replace(tzinfo=timezone.utc)


def test_non_future_contract_metadata_is_rejected() -> None:
    import pytest
    from amis.market_schemas import ObservationInput

    with pytest.raises(ValueError, match="only valid for futures"):
        ObservationInput(
            source="equity-test",
            asset_class="equity",
            venue="NYSE",
            symbol="ABC",
            timeframe="1d",
            quote_currency="USD",
            volume_type="shares",
            expiry_date="2027-03-19",
            contract_multiplier="50",
            observed_at=datetime.now(timezone.utc),
            open="10",
            high="11",
            low="9",
            close="10",
            volume="100",
        )


def test_database_rejects_invalid_ohlc_even_when_schema_is_bypassed() -> None:
    import pytest
    from sqlalchemy.exc import IntegrityError

    with TestClient(app):
        pass
    invalid = MarketObservation(
        source="direct-db-test",
        asset_class="equity",
        venue="TEST",
        symbol="INVALID-OHLC",
        timeframe="1d",
        quote_currency="USD",
        volume_type="shares",
        observed_at=datetime.now(timezone.utc),
        open=Decimal("10"),
        high=Decimal("9"),
        low=Decimal("8"),
        close=Decimal("10"),
        volume=Decimal("1"),
        quality_score=Decimal("1"),
        quality_flags=[],
    )
    with SessionLocal() as session:
        session.add(invalid)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_actionable_freshness_uses_timeframe_and_rejects_future_bars() -> None:
    from amis.market_quality import observation_is_fresh

    now = datetime.now(timezone.utc)
    assert observation_is_fresh(
        observed_at=now - timedelta(minutes=10), timeframe="5m", now=now
    )
    assert not observation_is_fresh(
        observed_at=now - timedelta(minutes=20), timeframe="5m", now=now
    )
    assert not observation_is_fresh(
        observed_at=now + timedelta(seconds=1), timeframe="5m", now=now
    )


def test_equity_discovery_fails_closed_without_adjustment_provenance() -> None:
    observations = bars(symbol="UNKNOWN-ADJUSTMENT", count=20)
    for item in observations:
        item["price_adjustment"] = "unknown"
    with TestClient(app) as client:
        ingest = client.post(
            "/v1/market/observations",
            json={"observations": observations},
            headers=API_HEADERS,
        )
        assert ingest.status_code == 200, ingest.text
        discovery = client.post(
            "/v1/discovery/UNKNOWN-ADJUSTMENT?asset_class=equity&venue=TEST&timeframe=5m",
            headers=API_HEADERS,
        )
        assert discovery.status_code == 200, discovery.text
        assert discovery.json() == []
