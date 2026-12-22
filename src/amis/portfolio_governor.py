from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Protocol

from .execution import GovernorApproval, OrderIntent, intent_digest


@dataclass(frozen=True)
class PortfolioState:
    version: str
    observed_at: datetime
    equity: Decimal
    open_stop_risk: Decimal
    gross_exposure: Decimal
    drawdown_fraction: Decimal
    factor_exposures: tuple[tuple[str, Decimal], ...]
    correlation_exposures: tuple[tuple[str, Decimal], ...]


class PortfolioStateProvider(Protocol):
    def snapshot(self) -> PortfolioState: ...


@dataclass(frozen=True)
class GovernorPolicy:
    max_single_risk_fraction: Decimal = Decimal("0.0025")
    max_portfolio_risk_fraction: Decimal = Decimal("0.01")
    max_gross_exposure_fraction: Decimal = Decimal("0.50")
    max_drawdown_fraction: Decimal = Decimal("0.05")
    max_leverage: Decimal = Decimal("1.0")
    max_factor_exposure_fraction: Decimal = Decimal("0.25")
    max_correlation_cluster_fraction: Decimal = Decimal("0.25")
    max_state_age_seconds: int = 10
    approval_ttl_seconds: int = 5


class GovernorRejected(RuntimeError):
    pass


class PortfolioGovernorService:
    """Independent, fail-closed portfolio gate used by the execution gateway."""

    def __init__(self, state_provider: PortfolioStateProvider, policy: GovernorPolicy) -> None:
        self._state_provider = state_provider
        self._policy = policy

    def authorize(self, intent: OrderIntent, portfolio_version: str) -> GovernorApproval:
        try:
            state = self._state_provider.snapshot()
        except Exception as exc:
            raise GovernorRejected("portfolio state unavailable") from exc
        now = datetime.now(timezone.utc)
        if not state.version or state.version != portfolio_version:
            raise GovernorRejected("portfolio version mismatch")
        if state.observed_at.tzinfo is None or state.observed_at.utcoffset() is None:
            raise GovernorRejected("portfolio timestamp must be timezone-aware")
        if state.observed_at > now or now - state.observed_at > timedelta(
            seconds=self._policy.max_state_age_seconds
        ):
            raise GovernorRejected("portfolio state is stale")
        if state.equity <= 0:
            raise GovernorRejected("portfolio equity must be positive")
        if intent.risk_amount <= 0 or intent.notional_amount <= 0:
            raise GovernorRejected("order must include positive risk and notional estimates")
        if intent.risk_amount / state.equity > self._policy.max_single_risk_fraction:
            raise GovernorRejected("single-order risk limit exceeded")
        if state.drawdown_fraction >= self._policy.max_drawdown_fraction:
            raise GovernorRejected("drawdown circuit breaker active")
        if (state.open_stop_risk + intent.risk_amount) / state.equity > self._policy.max_portfolio_risk_fraction:
            raise GovernorRejected("aggregate open-risk limit exceeded")
        gross_limit = min(self._policy.max_gross_exposure_fraction, self._policy.max_leverage)
        if (state.gross_exposure + intent.notional_amount) / state.equity > gross_limit:
            raise GovernorRejected("gross exposure or leverage limit exceeded")

        factors = dict(state.factor_exposures)
        for key, value in intent.factor_exposures:
            factors[key] = factors.get(key, Decimal("0")) + value
        if any(value / state.equity > self._policy.max_factor_exposure_fraction for value in factors.values()):
            raise GovernorRejected("common-factor exposure limit exceeded")

        clusters = dict(state.correlation_exposures)
        for key, value in intent.correlation_clusters:
            clusters[key] = clusters.get(key, Decimal("0")) + value
        if any(value / state.equity > self._policy.max_correlation_cluster_fraction for value in clusters.values()):
            raise GovernorRejected("correlation-cluster exposure limit exceeded")

        return GovernorApproval(
            approval_id=f"pg-{state.version}-{now.timestamp()}",
            intent_digest=intent_digest(intent),
            portfolio_version=state.version,
            issued_at=now,
            expires_at=now + timedelta(seconds=self._policy.approval_ttl_seconds),
            max_quantity=intent.quantity,
            max_notional=intent.notional_amount,
            decision="approved",
        )
