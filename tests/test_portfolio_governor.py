from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from amis.execution import OrderIntent, OrderSide, TradeEconomics
from amis.risk_controls import Exposure
from amis.portfolio_governor import (
    GovernorPolicy, GovernorRejected, PortfolioGovernorService, PortfolioState,
)


class StateProvider:
    def __init__(self, state):
        self.state = state
    def snapshot(self):
        return self.state


def make_intent(**overrides):
    values = dict(
        strategy_id="strategy", instrument_id="SPY", asset_class="etf",
        side=OrderSide.BUY, quantity=Decimal("1"), order_type="market",
        limit_price=None, idempotency_key="portfolio-gate-test-0001",
        risk_amount=Decimal("2"), notional_amount=Decimal("100"),
        factor_exposures=(("USD", Decimal("50")),),
        correlation_clusters=(("US_EQUITY", Decimal("50")),),\n        economics=TradeEconomics(Decimal("0.6"), Decimal("10"), Decimal("0.4"), Decimal("5"), spread=Decimal("0.2"), commission=Decimal("0.1"), slippage=Decimal("0.1")),
    )
    values.update(overrides)
    return OrderIntent(**values)


def make_state(**overrides):
    values = dict(
        version="portfolio-v1", observed_at=datetime.now(timezone.utc),
        equity=Decimal("1000"), open_stop_risk=Decimal("0"),
        gross_exposure=Decimal("0"), drawdown_fraction=Decimal("0"),
        factor_exposures=tuple(), correlation_exposures=tuple(),\n        feed_last_received_at=datetime.now(timezone.utc), feed_source_healthy=True, feed_sequence_gap=False,\n        data_quality_score=Decimal("0.99"), regime_known=True,
    )
    values.update(overrides)
    return PortfolioState(**values)


def test_governor_approves_within_all_caps():
    governor = PortfolioGovernorService(StateProvider(make_state()), GovernorPolicy())
    approval = governor.authorize(make_intent(), "portfolio-v1")
    assert approval.decision == "approved"


def test_governor_rejects_stale_portfolio():
    state = make_state(observed_at=datetime.now(timezone.utc) - timedelta(seconds=60))
    governor = PortfolioGovernorService(StateProvider(state), GovernorPolicy())
    with pytest.raises(GovernorRejected):
        governor.authorize(make_intent(), "portfolio-v1")


def test_governor_rejects_factor_concentration():
    state = make_state(factor_exposures=(("USD", Decimal("240")),))
    governor = PortfolioGovernorService(StateProvider(state), GovernorPolicy())
    with pytest.raises(GovernorRejected, match="factor"):
        governor.authorize(make_intent(), "portfolio-v1")


def test_governor_rejects_correlation_cluster_concentration():
    state = make_state(correlation_exposures=(("US_EQUITY", Decimal("240")),))
    governor = PortfolioGovernorService(StateProvider(state), GovernorPolicy())
    with pytest.raises(GovernorRejected, match="correlation"):
        governor.authorize(make_intent(), "portfolio-v1")


def test_governor_rejects_portfolio_version_race():
    governor = PortfolioGovernorService(StateProvider(make_state()), GovernorPolicy())
    with pytest.raises(GovernorRejected, match="version"):
        governor.authorize(make_intent(), "old-version")

def test_governor_rejects_high_pairwise_correlation_cluster():
    state = make_state(
        positions=(Exposure("QQQ", Decimal("1"), Decimal("100"), {"USD": Decimal("50")}),),
        pairwise_correlations=(("QQQ", "SPY", Decimal("0.90")),),
    )
    intent = make_intent(
        risk_amount=Decimal("2"),
        factor_exposures=(("USD", Decimal("50")),),
        correlation_clusters=tuple(),
    )
    governor = PortfolioGovernorService(StateProvider(state), GovernorPolicy())
    with pytest.raises(GovernorRejected, match="correlated cluster"):
        governor.authorize(intent, "portfolio-v1")

def test_governor_rejects_negative_cost_adjusted_ev():
    intent = make_intent(economics=TradeEconomics(
        Decimal("0.4"), Decimal("5"), Decimal("0.6"), Decimal("10"),
        spread=Decimal("1"), commission=Decimal("1"), slippage=Decimal("1"),
    ))
    governor = PortfolioGovernorService(StateProvider(make_state()), GovernorPolicy())
    with pytest.raises(GovernorRejected, match="expected value"):
        governor.authorize(intent, "portfolio-v1")


def test_governor_rejects_stale_feed_heartbeat():
    state = make_state(feed_last_received_at=datetime.now(timezone.utc) - timedelta(seconds=90))
    governor = PortfolioGovernorService(StateProvider(state), GovernorPolicy())
    with pytest.raises(GovernorRejected, match="stale"):
        governor.authorize(make_intent(), "portfolio-v1")


def test_governor_rejects_missing_economics():
    governor = PortfolioGovernorService(StateProvider(make_state()), GovernorPolicy())
    with pytest.raises(GovernorRejected, match="economics"):
        governor.authorize(make_intent(economics=None), "portfolio-v1")

def test_governor_policy_loads_conservative_risk_yaml():
    from amis.execution_runtime import load_governor_policy

    policy = load_governor_policy()
    assert policy.max_single_risk_fraction == Decimal("0.0025")
    assert policy.max_portfolio_risk_fraction == Decimal("0.01")
    assert policy.max_single_allocation_fraction == Decimal("0.10")
    assert policy.max_factor_exposure_fraction == Decimal("0.20")
    assert policy.max_pairwise_correlation == Decimal("0.75")
