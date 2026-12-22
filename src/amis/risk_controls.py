from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Mapping

ZERO = Decimal("0")
ONE = Decimal("1")


@dataclass(frozen=True)
class RiskLimits:
    max_position_risk: Decimal = Decimal("0.005")
    max_portfolio_open_risk: Decimal = Decimal("0.02")
    max_gross_exposure: Decimal = Decimal("0.50")
    max_single_name_exposure: Decimal = Decimal("0.10")
    max_factor_exposure: Decimal = Decimal("0.20")
    max_drawdown: Decimal = Decimal("0.08")
    max_leverage: Decimal = ONE
    max_pairwise_correlation: Decimal = Decimal("0.75")
    min_net_ev: Decimal = ZERO


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Exposure:
    name: str
    stop_risk: Decimal
    notional: Decimal
    factors: Mapping[str, Decimal] = field(default_factory=dict)


def correlation_and_factor_gate(
    positions: list[Exposure], proposed: Exposure,
    correlations: Mapping[tuple[str, str], Decimal], equity: Decimal,
    limits: RiskLimits = RiskLimits(),
) -> GateDecision:
    if equity <= ZERO or proposed.stop_risk < ZERO or proposed.notional < ZERO:
        return GateDecision(False, ("invalid equity or proposed exposure",))
    reasons: list[str] = []
    for existing in positions:
        rho = correlations.get((existing.name, proposed.name),
                               correlations.get((proposed.name, existing.name)))
        if rho is None or not Decimal("-1") <= rho <= ONE:
            reasons.append(f"missing or invalid correlation: {existing.name}/{proposed.name}")
        elif rho >= limits.max_pairwise_correlation and (
            existing.stop_risk + proposed.stop_risk > limits.max_position_risk
        ):
            reasons.append(f"correlated cluster risk breach: {existing.name}/{proposed.name}")
    all_positions = [*positions, proposed]
    factors = {key for item in all_positions for key in item.factors}
    for factor in factors:
        amount = sum((abs(item.factors.get(factor, ZERO)) for item in all_positions), ZERO)
        if amount / equity > limits.max_factor_exposure:
            reasons.append(f"factor exposure breach: {factor}")
    return GateDecision(not reasons, tuple(reasons))


def net_expected_value(
    *, probability_win: Decimal, gross_win: Decimal,
    probability_loss: Decimal, gross_loss: Decimal,
    spread: Decimal = ZERO, commission: Decimal = ZERO,
    slippage: Decimal = ZERO, funding: Decimal = ZERO,
    borrow: Decimal = ZERO, market_impact: Decimal = ZERO,
) -> Decimal:
    if not ZERO <= probability_win <= ONE or not ZERO <= probability_loss <= ONE:
        raise ValueError("probabilities must be in [0, 1]")
    if abs(probability_win + probability_loss - ONE) > Decimal("0.000001"):
        raise ValueError("win and loss probabilities must sum to one")
    costs_and_payoffs = (gross_win, gross_loss, spread, commission, slippage,
                         funding, borrow, market_impact)
    if any(value < ZERO for value in costs_and_payoffs):
        raise ValueError("payoffs and costs cannot be negative")
    return (probability_win * gross_win - probability_loss * gross_loss
            - spread - commission - slippage - funding - borrow - market_impact)


def feed_health_gate(
    *, observed_at: datetime, received_at: datetime, max_age_seconds: int = 30,
    source_healthy: bool = True, sequence_gap: bool = False,
) -> GateDecision:
    reasons: list[str] = []
    if observed_at.tzinfo is None or received_at.tzinfo is None:
        reasons.append("timestamps must be timezone-aware")
    else:
        age = (received_at.astimezone(timezone.utc) -
               observed_at.astimezone(timezone.utc)).total_seconds()
        if age < 0:
            reasons.append("future market timestamp")
        elif age > max_age_seconds:
            reasons.append("stale market feed")
    if not source_healthy:
        reasons.append("market data source heartbeat failed")
    if sequence_gap:
        reasons.append("market data sequence gap detected")
    return GateDecision(not reasons, tuple(reasons))


@dataclass
class GovernorState:
    halted: bool = False
    halt_reasons: tuple[str, ...] = ()


class PortfolioGovernor:
    """Independent fail-closed pre-trade gate; it never submits broker orders."""

    def __init__(self, limits: RiskLimits = RiskLimits()) -> None:
        self.limits = limits
        self.state = GovernorState()

    def evaluate(
        self, *, equity: Decimal | None, open_stop_risk: Decimal | None,
        proposed_stop_risk: Decimal | None, gross_notional: Decimal | None,
        proposed_notional: Decimal | None, drawdown: Decimal | None,
        feed_ok: bool, net_ev: Decimal | None,
    ) -> GateDecision:
        if self.state.halted:
            return GateDecision(False, self.state.halt_reasons or ("governor latched halted",))
        inputs = (equity, open_stop_risk, proposed_stop_risk, gross_notional,
                  proposed_notional, drawdown, net_ev)
        if any(value is None for value in inputs):
            self.state.halted = True
            self.state.halt_reasons = ("missing risk input; fail-closed halt",)
            return GateDecision(False, self.state.halt_reasons)
        assert equity is not None and open_stop_risk is not None
        assert proposed_stop_risk is not None and gross_notional is not None
        assert proposed_notional is not None and drawdown is not None and net_ev is not None
        reasons: list[str] = []
        if equity <= ZERO:
            reasons.append("non-positive equity")
        else:
            if proposed_stop_risk / equity > self.limits.max_position_risk:
                reasons.append("single-position stop risk limit breached")
            if (open_stop_risk + proposed_stop_risk) / equity > self.limits.max_portfolio_open_risk:
                reasons.append("aggregate open stop-risk limit breached")
            if (gross_notional + proposed_notional) / equity > self.limits.max_gross_exposure:
                reasons.append("gross exposure limit breached")
            if proposed_notional / equity > self.limits.max_single_name_exposure:
                reasons.append("single-name notional limit breached")
            if proposed_notional / equity > self.limits.max_leverage:
                reasons.append("leverage limit breached")
        if drawdown >= self.limits.max_drawdown:
            reasons.append("drawdown circuit breaker active")
        if not feed_ok:
            reasons.append("market data gate failed")
        if net_ev <= self.limits.min_net_ev:
            reasons.append("net expected value does not clear hurdle")
        if reasons:
            self.state.halted = True
            self.state.halt_reasons = tuple(reasons)
            return GateDecision(False, tuple(reasons))
        return GateDecision(True, ())

    def reset_after_review(self, *, operator_authorized: bool, reconciliation_clean: bool) -> None:
        if not operator_authorized or not reconciliation_clean:
            raise PermissionError("manual authorization and clean reconciliation required")
        self.state = GovernorState()


class OrderStatus(StrEnum):
    CREATED = "created"
    SUBMITTED = "submitted"
    ACKNOWLEDGED = "acknowledged"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCEL_PENDING = "cancel_pending"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    UNKNOWN = "unknown"


@dataclass
class OrderLedger:
    """Local idempotency state only; authoritative broker reconciliation is external."""

    orders: dict[str, OrderStatus] = field(default_factory=dict)
    halted: bool = False

    def register(self, client_order_id: str) -> GateDecision:
        if self.halted:
            return GateDecision(False, ("order ledger halted",))
        if not client_order_id or len(client_order_id) > 128:
            return GateDecision(False, ("invalid client order id",))
        if client_order_id in self.orders:
            return GateDecision(False, ("duplicate client order id",))
        self.orders[client_order_id] = OrderStatus.CREATED
        return GateDecision(True, ())

    def transition(self, client_order_id: str, status: OrderStatus) -> GateDecision:
        transitions = {
            OrderStatus.CREATED: {OrderStatus.SUBMITTED, OrderStatus.REJECTED},
            OrderStatus.SUBMITTED: {OrderStatus.ACKNOWLEDGED, OrderStatus.REJECTED, OrderStatus.UNKNOWN},
            OrderStatus.ACKNOWLEDGED: {OrderStatus.PARTIALLY_FILLED, OrderStatus.FILLED, OrderStatus.CANCEL_PENDING, OrderStatus.UNKNOWN},
            OrderStatus.PARTIALLY_FILLED: {OrderStatus.PARTIALLY_FILLED, OrderStatus.FILLED, OrderStatus.CANCEL_PENDING, OrderStatus.UNKNOWN},
            OrderStatus.CANCEL_PENDING: {OrderStatus.CANCELLED, OrderStatus.PARTIALLY_FILLED, OrderStatus.FILLED, OrderStatus.UNKNOWN},
        }
        if client_order_id not in self.orders or status not in transitions.get(
            self.orders.get(client_order_id, OrderStatus.UNKNOWN), set()
        ):
            self.halted = True
            if client_order_id in self.orders:
                self.orders[client_order_id] = OrderStatus.UNKNOWN
            return GateDecision(False, ("unknown order or invalid/ambiguous transition; reconcile",))
        self.orders[client_order_id] = status
        return GateDecision(True, ())

    def reconcile(self, broker_statuses: Mapping[str, OrderStatus]) -> GateDecision:
        if set(broker_statuses) != set(self.orders) or any(
            broker_statuses[key] != value for key, value in self.orders.items()
        ):
            self.halted = True
            return GateDecision(False, ("broker/local order set or status mismatch",))
        return GateDecision(True, ())


def credential_safety_gate(
    *, environment: str, api_key: str, secret_in_source_control: bool = False,
) -> GateDecision:
    reasons: list[str] = []
    if secret_in_source_control:
        reasons.append("credential detected in source control")
    if environment == "production":
        if len(api_key) < 32:
            reasons.append("production API key must be at least 32 characters")
        if api_key.lower().startswith(("replace", "change", "development", "example")):
            reasons.append("placeholder credential prohibited in production")
    return GateDecision(not reasons, tuple(reasons))


def recovery_readiness_gate(
    *, backup_age_hours: Decimal | None, restore_test_passed: bool,
    rollback_artifact_available: bool, max_backup_age_hours: Decimal = Decimal("24"),
) -> GateDecision:
    reasons: list[str] = []
    if backup_age_hours is None or backup_age_hours < ZERO:
        reasons.append("backup age unavailable or invalid")
    elif backup_age_hours > max_backup_age_hours:
        reasons.append("backup exceeds maximum permitted age")
    if not restore_test_passed:
        reasons.append("restore test not verified")
    if not rollback_artifact_available:
        reasons.append("known-good rollback artifact unavailable")
    return GateDecision(not reasons, tuple(reasons))


def operational_health_gate(
    *, database_ok: bool, feed_ok: bool, risk_governor_ok: bool,
    alert_delivery_ok: bool, reconciliation_ok: bool,
) -> GateDecision:
    failed = [name for name, ok in {
        "database": database_ok, "market_feed": feed_ok,
        "risk_governor": risk_governor_ok, "alert_delivery": alert_delivery_ok,
        "order_reconciliation": reconciliation_ok,
    }.items() if not ok]
    return GateDecision(not failed, tuple(f"critical dependency unhealthy: {name}" for name in failed))


def failure_injection_gate(failures: set[str]) -> GateDecision:
    known = {"database_down", "feed_stale", "broker_timeout", "duplicate_order",
             "secret_missing", "backup_missing", "alert_channel_down", "clock_skew"}
    if failures - known:
        return GateDecision(False, ("unknown failure condition; fail closed",))
    return GateDecision(not failures, tuple(sorted(failures)))
