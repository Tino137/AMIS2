from decimal import Decimal

import pytest

from amis.risk import evaluate_opportunity_risk, risk_at_invalidation


def test_risk_at_invalidation() -> None:
    assert risk_at_invalidation(Decimal("1000"), Decimal("0.02")) == Decimal("20")


def test_risk_rejects_invalid_loss_fraction() -> None:
    with pytest.raises(ValueError):
        risk_at_invalidation(Decimal("1000"), Decimal("1.1"))


def test_risk_governor_rejects_high_loss() -> None:
    decision = evaluate_opportunity_risk(
        capital_required=Decimal("1000"),
        failure_loss=Decimal("30"),
        confidence_score=Decimal("0.9"),
        data_quality_score=Decimal("0.95"),
        composite_score=Decimal("0.8"),
        max_single_risk_fraction=Decimal("0.02"),
        min_confidence_score=Decimal("0.7"),
        min_data_quality_score=Decimal("0.9"),
        min_opportunity_score=Decimal("0.6"),
    )
    assert decision.allowed is False
    assert any("risk fraction" in reason for reason in decision.reasons)


def test_risk_rejects_low_data_quality_and_confidence() -> None:
    decision = evaluate_opportunity_risk(
        capital_required=Decimal("1000"),
        failure_loss=Decimal("10"),
        confidence_score=Decimal("0.5"),
        data_quality_score=Decimal("0.5"),
        composite_score=Decimal("0.8"),
        max_single_risk_fraction=Decimal("0.02"),
        min_confidence_score=Decimal("0.7"),
        min_data_quality_score=Decimal("0.9"),
        min_opportunity_score=Decimal("0.6"),
    )
    assert decision.allowed is False
    assert len(decision.reasons) == 2



def test_portfolio_governor_blocks_excess_gross_exposure() -> None:
    from amis.risk import evaluate_portfolio_constraints

    decision = evaluate_portfolio_constraints(
        equity=Decimal("10000"),
        current_portfolio_risk=Decimal("500"),
        proposed_risk=Decimal("100"),
        current_gross_exposure=Decimal("7000"),
        proposed_notional=Decimal("1500"),
        current_drawdown=Decimal("0.05"),
        max_portfolio_risk_fraction=Decimal("0.10"),
        max_gross_exposure_fraction=Decimal("0.80"),
        max_drawdown_fraction=Decimal("0.15"),
    )
    assert decision.allowed is False
    assert any("gross exposure" in reason for reason in decision.reasons)


def test_portfolio_drawdown_circuit_breaker_blocks_new_risk() -> None:
    from amis.risk import evaluate_portfolio_constraints

    decision = evaluate_portfolio_constraints(
        equity=Decimal("10000"),
        current_portfolio_risk=Decimal("200"),
        proposed_risk=Decimal("50"),
        current_gross_exposure=Decimal("4000"),
        proposed_notional=Decimal("500"),
        current_drawdown=Decimal("0.16"),
        max_portfolio_risk_fraction=Decimal("0.10"),
        max_gross_exposure_fraction=Decimal("0.80"),
        max_drawdown_fraction=Decimal("0.15"),
    )
    assert decision.allowed is False
    assert any("drawdown circuit breaker" in reason for reason in decision.reasons)
