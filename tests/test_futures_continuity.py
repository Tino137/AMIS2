from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from amis.futures_continuity import FuturesContractBar, build_additively_back_adjusted_series


def bar(contract: str, expiry: date, day: int, close: str) -> FuturesContractBar:
    price = Decimal(close)
    return FuturesContractBar(
        contract_symbol=contract,
        expiry_date=expiry,
        observed_at=datetime(2027, 3, day, 16, 0, tzinfo=timezone.utc),
        open=price,
        high=price + Decimal("1"),
        low=price - Decimal("1"),
        close=price,
        volume=Decimal("100"),
    )


def test_futures_roll_is_overlap_verified_and_back_adjusted() -> None:
    bars = [
        bar("ESH27", date(2027, 3, 19), 10, "100"),
        bar("ESM27", date(2027, 6, 18), 10, "105"),
        bar("ESH27", date(2027, 3, 19), 15, "101"),
        bar("ESM27", date(2027, 6, 18), 15, "106"),
    ]
    series, rolls = build_additively_back_adjusted_series(
        bars, root_symbol="ES", roll_days_before_expiry=5
    )
    assert len(series) == 2
    assert len(rolls) == 1
    assert rolls[0].from_contract == "ESH27"
    assert rolls[0].to_contract == "ESM27"
    assert rolls[0].additive_gap == Decimal("5")
    assert series[0].active_contract == "ESH27"
    assert series[1].active_contract == "ESM27"
    assert series[0].additive_back_adjustment == Decimal("5")
    assert series[0].close == Decimal("105")
    assert Decimal("101") + rolls[0].additive_gap == series[1].close == Decimal("106")


def test_futures_roll_without_same_timestamp_overlap_fails_closed() -> None:
    bars = [
        bar("ESH27", date(2027, 3, 19), 10, "100"),
        bar("ESM27", date(2027, 6, 18), 15, "106"),
    ]
    with pytest.raises(ValueError, match="roll lacks same-timestamp overlap"):
        build_additively_back_adjusted_series(
            bars, root_symbol="ES", roll_days_before_expiry=5
        )


def test_futures_splicer_rejects_invalid_ohlc_and_duplicate_bars() -> None:
    invalid = bar("ESH27", date(2027, 3, 19), 10, "100")
    invalid = FuturesContractBar(
        contract_symbol=invalid.contract_symbol,
        expiry_date=invalid.expiry_date,
        observed_at=invalid.observed_at,
        open=Decimal("100"),
        high=Decimal("99"),
        low=Decimal("98"),
        close=Decimal("100"),
        volume=Decimal("1"),
    )
    with pytest.raises(ValueError, match="invalid futures OHLC"):
        build_additively_back_adjusted_series([invalid], root_symbol="ES")

    valid = bar("ESH27", date(2027, 3, 19), 10, "100")
    with pytest.raises(ValueError, match="duplicate contract bar"):
        build_additively_back_adjusted_series([valid, valid], root_symbol="ES")


def test_continuous_futures_splicer_is_exposed_through_authenticated_api() -> None:
    from fastapi.testclient import TestClient

    from amis.api import app

    headers = {"X-AMIS-API-Key": "test-api-key-1234567890"}
    observations = [
        {
            "source": "roll-test",
            "asset_class": "future",
            "venue": "CME",
            "symbol": "ESH26",
            "timeframe": "1d",
            "quote_currency": "USD",
            "volume_type": "contracts",
            "expiry_date": "2026-10-15",
            "contract_multiplier": "50",
            "observed_at": "2026-10-08T16:00:00+00:00",
            "open": "99",
            "high": "101",
            "low": "98",
            "close": "100",
            "volume": "1000",
        },
        {
            "source": "roll-test",
            "asset_class": "future",
            "venue": "CME",
            "symbol": "ESZ26",
            "timeframe": "1d",
            "quote_currency": "USD",
            "volume_type": "contracts",
            "expiry_date": "2026-12-18",
            "contract_multiplier": "50",
            "observed_at": "2026-10-10T16:00:00+00:00",
            "open": "105",
            "high": "107",
            "low": "104",
            "close": "106",
            "volume": "1200",
        },
        {
            "source": "roll-test",
            "asset_class": "future",
            "venue": "CME",
            "symbol": "ESH26",
            "timeframe": "1d",
            "quote_currency": "USD",
            "volume_type": "contracts",
            "expiry_date": "2026-10-15",
            "contract_multiplier": "50",
            "observed_at": "2026-10-10T16:00:00+00:00",
            "open": "100",
            "high": "102",
            "low": "99",
            "close": "101",
            "volume": "900",
        },
    ]
    with TestClient(app) as client:
        ingest = client.post(
            "/v1/market/observations",
            json={"observations": observations},
            headers=headers,
        )
        assert ingest.status_code == 200, ingest.text
        response = client.get(
            "/v1/market/futures/continuous/ES",
            params=[
                ("contract_symbols", "ESH26"),
                ("contract_symbols", "ESZ26"),
                ("source", "roll-test"),
                ("timeframe", "1d"),
                ("roll_days_before_expiry", "5"),
            ],
            headers=headers,
        )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["adjustment_method"] == "additive_back_adjustment"
    assert len(payload["bars"]) == 2
    assert payload["bars"][0]["active_contract"] == "ESH26"
    assert payload["bars"][1]["active_contract"] == "ESZ26"
    assert Decimal(payload["rolls"][0]["additive_gap"]) == Decimal("5")
