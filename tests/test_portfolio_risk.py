from decimal import Decimal

import pytest

from amis.portfolio_risk import (
    allocate_budget,
    allocate_capital,
    allocate_portfolio_risk_budget,
    drawdown_statistics,
    kelly_fraction,
    simulate_risk_of_ruin,
    size_position,
    volatility_scale,
)


def test_volatility_target_reduces_risk_when_realized_vol_is_high() -> None:
    assert volatility_scale(Decimal("0.20"), Decimal("0.40")) == Decimal("0.500000")


def test_volatility_scale_is_clamped() -> None:
    assert volatility_scale(Decimal("0.20"), Decimal("0.01")) == Decimal("1.000000")
    assert volatility_scale(
        Decimal("0.01"), Decimal("0.40"), min_scale=Decimal("0.25")
    ) == Decimal("0.250000")


def test_fractional_kelly_is_capped_and_never_negative() -> None:
    assert kelly_fraction(Decimal("0.60"), Decimal("1.50")) == Decimal("0.166667")
    assert kelly_fraction(Decimal("0.40"), Decimal("1.00")) == Decimal("0.000000")


def test_position_size_respects_stop_risk_and_notional_cap() -> None:
    result = size_position(
        equity=Decimal("10000"),
        entry_price=Decimal("100"),
        invalidation_price=Decimal("95"),
        risk_fraction=Decimal("0.01"),
        contract_multiplier=Decimal("1"),
        lot_size=Decimal("1"),
        max_notional_fraction=Decimal("0.20"),
        slippage_per_unit=Decimal("0.05"),
        fees_per_unit=Decimal("0.05"),
    )
    assert result.accepted is True
    assert result.quantity == Decimal("19")
    assert result.notional == Decimal("1900.00000000")
    assert result.risk_amount == Decimal("96.90000000")
    assert result.risk_fraction <= Decimal("0.01")


def test_position_size_rejects_below_minimum_lot() -> None:
    result = size_position(
        equity=Decimal("100"),
        entry_price=Decimal("100"),
        invalidation_price=Decimal("90"),
        risk_fraction=Decimal("0.001"),
        lot_size=Decimal("1"),
        max_notional_fraction=Decimal("0.20"),
    )
    assert result.accepted is False
    assert result.quantity == Decimal("0")
    assert result.reasons


def test_drawdown_statistics_tracks_peak_to_trough() -> None:
    result = drawdown_statistics(
        [Decimal("100"), Decimal("120"), Decimal("90"), Decimal("110"), Decimal("80")]
    )
    assert result.maximum_drawdown == Decimal("0.333333")
    assert result.current_drawdown == Decimal("0.333333")
    assert result.peak_equity == Decimal("120")
    assert result.current_equity == Decimal("80")


def test_drawdown_rejects_non_positive_equity() -> None:
    with pytest.raises(ValueError):
        drawdown_statistics([Decimal("100"), Decimal("0")])


def test_capital_allocation_respects_reserve_and_single_name_cap() -> None:
    allocation = allocate_budget(
        Decimal("80000"),
        {"equity": Decimal("0.60"), "forex": Decimal("0.30"), "crypto": Decimal("0.10")},
        Decimal("40000"),
    )
    assert allocation["equity"] == Decimal("40000.00000000")
    assert allocation["forex"] == Decimal("30000.00000000")
    assert allocation["crypto"] == Decimal("10000.00000000")
    assert sum(allocation.values(), Decimal("0")) == Decimal("80000.00000000")


def test_risk_of_ruin_simulation_is_reproducible() -> None:
    args = {
        "probability_win": Decimal("0.55"),
        "win_loss_ratio": Decimal("1.50"),
        "risk_fraction": Decimal("0.01"),
        "ruin_floor_fraction": Decimal("0.20"),
        "trades_per_simulation": 100,
        "simulations": 500,
        "seed": 17,
    }
    first = simulate_risk_of_ruin(**args)
    second = simulate_risk_of_ruin(**args)
    assert first == second
    assert Decimal("0") <= first.probability_of_ruin <= Decimal("1")
    assert first.p95_max_drawdown >= first.expected_max_drawdown
    assert first.simulations == 500


def test_risk_of_ruin_rejects_full_equity_risk() -> None:
    with pytest.raises(ValueError):
        simulate_risk_of_ruin(
            probability_win=Decimal("0.55"),
            win_loss_ratio=Decimal("1.5"),
            risk_fraction=Decimal("1"),
        )


def test_capital_allocation_preserves_reserve_and_caps_each_name() -> None:
    allocation = allocate_capital(
        equity=Decimal("100000"),
        reserve_fraction=Decimal("0.20"),
        weights={"A": Decimal("0.60"), "B": Decimal("0.30"), "C": Decimal("0.10")},
        max_single_allocation_fraction=Decimal("0.20"),
    )
    assert sum(allocation.values(), Decimal("0")) <= Decimal("80000")
    assert max(allocation.values()) <= Decimal("20000")


def test_portfolio_risk_budget_caps_single_trade_and_total_risk() -> None:
    allocation = allocate_portfolio_risk_budget(
        equity=Decimal("100000"),
        weights={"A": Decimal("0.50"), "B": Decimal("0.30"), "C": Decimal("0.20")},
        max_portfolio_risk_fraction=Decimal("0.10"),
        max_single_risk_fraction=Decimal("0.02"),
    )
    assert sum(allocation.values(), Decimal("0")) == Decimal("6000.00000000")
    assert max(allocation.values()) <= Decimal("2000.00000000")
