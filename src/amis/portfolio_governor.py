from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Protocol

from .execution import GovernorApproval, OrderIntent, intent_digest
from .risk_controls import Exposure, RiskLimits, correlation_and_factor_gate, feed_health_gate, net_expected_value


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
    positions: tuple[Exposure, ...] = ()
    pairwise_correlations: tuple[tuple[str, str, Decimal], ...] = ()
    feed_last_received_at: datetime | None = None
    feed_source_healthy: bool = False
    feed_sequence_gap: bool = True
    data_quality_score: Decimal | None = None
    regime_known: bool = False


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
    max_correlation_cluster_fraction: Decimal = Decimal("0.20")
    max_pairwise_correlation: Decimal = Decimal("0.75")
    max_single_allocation_fraction: Decimal = Decimal("0.10")
    min_data_quality_score: Decimal = Decimal("0.98")
    unknown_regime_blocks_execution: bool = True
    max_state_age_seconds: int = 10
    max_market_data_age_seconds: int = 30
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
        if state.data_quality_score is None or state.data_quality_score < self._policy.min_data_quality_score:
            raise GovernorRejected("market-data quality score is missing or below policy")
        if self._policy.unknown_regime_blocks_execution and not state.regime_known:
            raise GovernorRejected("market regime is unknown")
        if state.feed_last_received_at is None:
            raise GovernorRejected("market-data heartbeat unavailable")
        feed_decision = feed_health_gate(
            observed_at=state.feed_last_received_at,
            received_at=now,
            max_age_seconds=self._policy.max_market_data_age_seconds,
            source_healthy=state.feed_source_healthy,
            sequence_gap=state.feed_sequence_gap,
        )
        if not feed_decision.allowed:
            raise GovernorRejected("; ".join(feed_decision.reasons))
        if intent.economics is None:
            raise GovernorRejected("cost-adjusted trade economics are missing")
        economics = intent.economics
        try:
            net_ev = net_expected_value(
                probability_win=economics.probability_win,
                gross_win=economics.gross_win,
                probability_loss=economics.probability_loss,
                gross_loss=economics.gross_loss,
                spread=economics.spread,
                commission=economics.commission,
                slippage=economics.slippage,
                funding=economics.funding,
                borrow=economics.borrow,
                market_impact=economics.market_impact,
            )
        except ValueError as exc:
            raise GovernorRejected("invalid trade economics") from exc
        if net_ev <= 0:
            raise GovernorRejected("cost-adjusted expected value must be positive")
        if intent.risk_amount <= 0 or intent.notional_amount <= 0:
            raise GovernorRejected("order must include positive risk and notional estimates")
        if intent.risk_amount / state.equity > self._policy.max_single_risk_fraction:
            raise GovernorRejected("single-order risk limit exceeded")
        if state.drawdown_fraction >= self._policy.max_drawdown_fraction:
            raise GovernorRejected("drawdown circuit breaker active")
        if (state.open_stop_risk + intent.risk_amount) / state.equity > self._policy.max_portfolio_risk_fraction:
            raise GovernorRejected("aggregate open-risk limit exceeded")
        gross_limit = min(self._policy.max_gross_exposure_fraction, self._policy.max_leverage)
        if intent.notional_amount / state.equity > self._policy.max_single_allocation_fraction:
            raise GovernorRejected("single-instrument allocation limit exceeded")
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

        # Reuse the research risk-control correlation gate at the actual order boundary.
        normalized_positions = [
            Exposure(
                name=position.name,
                stop_risk=position.stop_risk / state.equity,
                notional=position.notional / state.equity,
                factors={key: value / state.equity for key, value in position.factors.items()},
            )
            for position in state.positions
        ]
        proposed_exposure = Exposure(
            name=intent.instrument_id,
            stop_risk=intent.risk_amount / state.equity,
            notional=intent.notional_amount / state.equity,
            factors={key: value / state.equity for key, value in intent.factor_exposures},
        )
        correlation_map = {
            (left, right): value for left, right, value in state.pairwise_correlations
        }
        correlation_decision = correlation_and_factor_gate(
            normalized_positions,
            proposed_exposure,
            correlation_map,
            Decimal("1"),
            RiskLimits(
                max_position_risk=self._policy.max_single_risk_fraction,
                max_factor_exposure=self._policy.max_factor_exposure_fraction,
                max_pairwise_correlation=self._policy.max_pairwise_correlation,
            ),
        )
        if not correlation_decision.allowed:
            raise GovernorRejected("; ".join(correlation_decision.reasons))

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
