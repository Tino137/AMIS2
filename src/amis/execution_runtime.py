from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import yaml

from .execution import AccountSnapshot, ExecutionGateway, PaperBroker
from .portfolio_governor import (
    GovernorPolicy, PortfolioGovernorService, PortfolioState, PortfolioStateProvider,
)


class UnavailablePortfolioStateProvider:
    """No fabricated account state: execution remains blocked until real paper state is wired."""

    def snapshot(self) -> PortfolioState:
        raise RuntimeError("portfolio state source is not configured")


def load_governor_policy(path: str | Path = "config/risk.yaml") -> GovernorPolicy:
    with Path(path).open("r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle) or {}
    risk = config.get("risk")
    if not isinstance(risk, dict):
        raise ValueError("risk configuration is missing")
    return GovernorPolicy(
        max_single_risk_fraction=Decimal(str(risk["max_single_opportunity_risk_fraction"])),
        max_portfolio_risk_fraction=Decimal(str(risk["max_portfolio_risk_fraction"])),
        max_gross_exposure_fraction=Decimal(str(risk["max_gross_exposure_fraction"])),
        max_single_allocation_fraction=Decimal(str(risk["max_single_allocation_fraction"])),
        max_drawdown_fraction=Decimal(str(risk["max_drawdown_fraction"])),
        max_leverage=Decimal(str(risk["max_leverage"])),
        max_factor_exposure_fraction=Decimal(str(risk["max_factor_exposure_fraction"])),
        max_correlation_cluster_fraction=Decimal(str(risk["max_factor_exposure_fraction"])),
        max_pairwise_correlation=Decimal(str(risk["max_pairwise_correlation"])),
        min_data_quality_score=Decimal(str(risk["min_data_quality_score"])),
        unknown_regime_blocks_execution=bool(risk["unknown_regime_blocks_execution"]),
    )


def build_default_execution_gateway() -> ExecutionGateway:
    broker = PaperBroker(AccountSnapshot(
        account_id="amis-paper-unconfigured",
        currency="USD",
        cash=Decimal("0"),
        equity=Decimal("0"),
        positions=tuple(),
        observed_at=datetime.now(timezone.utc),
    ))
    governor = PortfolioGovernorService(
        UnavailablePortfolioStateProvider(),
        load_governor_policy(),
    )
    return ExecutionGateway(governor, broker)
