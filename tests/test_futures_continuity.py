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
    assert series[0].close + series[0].additive_back_adjustment == series[1].close
    assert series[0].close == series[1].close == Decimal("106")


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
