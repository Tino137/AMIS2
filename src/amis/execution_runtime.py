from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from .execution import AccountSnapshot, ExecutionGateway, PaperBroker
from .portfolio_governor import (
    GovernorPolicy, PortfolioGovernorService, PortfolioState, PortfolioStateProvider,
)


class UnavailablePortfolioStateProvider:
    """No fabricated account state: execution remains blocked until real paper state is wired."""

    def snapshot(self) -> PortfolioState:
        raise RuntimeError("portfolio state source is not configured")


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
        GovernorPolicy(),
    )
    return ExecutionGateway(governor, broker)
