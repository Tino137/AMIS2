from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from amis.risk_controls import (
    Exposure, OrderLedger, OrderStatus, PortfolioGovernor, RiskLimits,
    credential_safety_gate, correlation_and_factor_gate, failure_injection_gate,
    feed_health_gate, net_expected_value, operational_health_gate,
    recovery_readiness_gate,
)


def test_correlated_positions_and_factor_caps_block() -> None:
    limits = RiskLimits(max_position_risk=Decimal("0.01"))
    a = Exposure("EURUSD", Decimal("0.006"), Decimal("1000"), {"USD": Decimal("15000")})
    b = Exposure("GBPUSD", Decimal("0.006"), Decimal("1000"), {"USD": Decimal("10000")})
    result = correlation_and_factor_gate(
        [a], b, {("EURUSD", "GBPUSD"): Decimal("0.90")}, Decimal("100000"), limits,
    )
    assert not result.allowed
    assert any("correlated cluster" in reason for reason in result.reasons)
    assert any("factor exposure" in reason for reason in result.reasons)


def test_missing_correlation_fails_closed() -> None:
    result = correlation_and_factor_gate(
        [Exposure("A", Decimal("1"), Decimal("10"))],
        Exposure("B", Decimal("1"), Decimal("10")), {}, Decimal("1000"),
    )
    assert not result.allowed


def test_cost_adjusted_ev_deducts_all_costs() -> None:
    ev = net_expected_value(
        probability_win=Decimal("0.55"), gross_win=Decimal("100"),
        probability_loss=Decimal("0.45"), gross_loss=Decimal("80"),
        spread=Decimal("2"), commission=Decimal("1"), slippage=Decimal("3"),
        funding=Decimal("1"), borrow=Decimal("1"), market_impact=Decimal("2"),
    )
    assert ev == Decimal("1.00")


def test_ev_rejects_invalid_probability_sum() -> None:
    with pytest.raises(ValueError):
        net_expected_value(
            probability_win=Decimal("0.6"), gross_win=Decimal("100"),
            probability_loss=Decimal("0.5"), gross_loss=Decimal("80"),
        )


def test_stale_future_gap_and_unhealthy_feeds_are_rejected() -> None:
    now = datetime.now(timezone.utc)
    assert not feed_health_gate(observed_at=now - timedelta(seconds=31), received_at=now).allowed
    assert not feed_health_gate(observed_at=now + timedelta(seconds=1), received_at=now).allowed
    assert not feed_health_gate(observed_at=now, received_at=now, sequence_gap=True).allowed
    assert not feed_health_gate(observed_at=now, received_at=now, source_healthy=False).allowed


def test_governor_enforces_limits_and_latches() -> None:
    governor = PortfolioGovernor()
    result = governor.evaluate(
        equity=Decimal("10000"), open_stop_risk=Decimal("190"),
        proposed_stop_risk=Decimal("20"), gross_notional=Decimal("1000"),
        proposed_notional=Decimal("500"), drawdown=Decimal("0.01"),
        feed_ok=True, net_ev=Decimal("10"),
    )
    assert not result.allowed and governor.state.halted
    assert not governor.evaluate(
        equity=Decimal("10000"), open_stop_risk=Decimal("0"),
        proposed_stop_risk=Decimal("1"), gross_notional=Decimal("0"),
        proposed_notional=Decimal("10"), drawdown=Decimal("0"),
        feed_ok=True, net_ev=Decimal("10"),
    ).allowed


def test_governor_missing_input_halts_and_reset_requires_review() -> None:
    governor = PortfolioGovernor()
    result = governor.evaluate(
        equity=None, open_stop_risk=Decimal("0"), proposed_stop_risk=Decimal("1"),
        gross_notional=Decimal("0"), proposed_notional=Decimal("1"),
        drawdown=Decimal("0"), feed_ok=True, net_ev=Decimal("1"),
    )
    assert not result.allowed and governor.state.halted
    with pytest.raises(PermissionError):
        governor.reset_after_review(operator_authorized=False, reconciliation_clean=True)
    governor.reset_after_review(operator_authorized=True, reconciliation_clean=True)
    assert not governor.state.halted


def test_order_ledger_prevents_duplicate_unknown_and_mismatched_orders() -> None:
    ledger = OrderLedger()
    assert ledger.register("client-1").allowed
    assert not ledger.register("client-1").allowed
    assert ledger.transition("client-1", OrderStatus.SUBMITTED).allowed
    assert ledger.transition("client-1", OrderStatus.ACKNOWLEDGED).allowed
    assert not ledger.reconcile({"client-1": OrderStatus.FILLED}).allowed
    assert ledger.halted
    other = OrderLedger()
    assert not other.transition("not-known", OrderStatus.FILLED).allowed


def test_security_recovery_monitoring_and_failure_gates_fail_closed() -> None:
    assert not credential_safety_gate(environment="production", api_key="replace-me").allowed
    assert not credential_safety_gate(
        environment="production", api_key="x" * 40, secret_in_source_control=True,
    ).allowed
    assert not recovery_readiness_gate(
        backup_age_hours=Decimal("48"), restore_test_passed=False,
        rollback_artifact_available=False,
    ).allowed
    assert not operational_health_gate(
        database_ok=True, feed_ok=True, risk_governor_ok=True,
        alert_delivery_ok=False, reconciliation_ok=True,
    ).allowed
    for fault in ("database_down", "feed_stale", "broker_timeout", "duplicate_order",
                  "secret_missing", "backup_missing", "alert_channel_down", "clock_skew"):
        assert not failure_injection_gate({fault}).allowed
    assert failure_injection_gate(set()).allowed
