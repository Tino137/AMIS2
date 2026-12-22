from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from .execution import (
    AccountSnapshot, ExecutionGateway, ExecutionRejected, PaperBroker,
    GovernorApproval, OrderIntent,
)


class UnconfiguredGovernor:
    """Safe default until a production portfolio-state source is wired and verified."""

    def authorize(self, intent: OrderIntent, portfolio_version: str) -> GovernorApproval:
        raise ExecutionRejected("portfolio governor is not configured; all orders are blocked")


def build_default_execution_gateway() -> ExecutionGateway:
    paper = PaperBroker(AccountSnapshot(
        account_id="amis-paper-unconfigured",
        currency="USD",
        cash=Decimal("0"),
        equity=Decimal("0"),
        positions=tuple(),
        observed_at=datetime.now(timezone.utc),
    ))
    return ExecutionGateway(UnconfiguredGovernor(), paper)
