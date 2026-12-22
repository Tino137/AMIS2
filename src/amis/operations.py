from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from .alerts import Alert, AlertDispatcher
from .execution import AccountSnapshot, BrokerOrder, BrokerPosition
from .reconciliation import reconcile_order, reconcile_positions


class BrokerReadAdapter(Protocol):
    def get_account_snapshot(self) -> AccountSnapshot: ...
    def get_order(self, client_order_id: str) -> BrokerOrder | None: ...


@dataclass(frozen=True)
class ExpectedBrokerState:
    positions: tuple[BrokerPosition, ...]
    orders: tuple[BrokerOrder, ...]
    cash: Decimal
    equity: Decimal


@dataclass(frozen=True)
class OperationsResult:
    healthy: bool
    halted: bool
    discrepancies: tuple[str, ...]
    alert_delivery: dict[str, bool]


class OperationsController:
    """Reconcile external broker truth; discrepancies latch a new-risk halt."""

    def __init__(self, broker: BrokerReadAdapter, alerts: AlertDispatcher) -> None:
        self._broker = broker
        self._alerts = alerts
        self._halted = False

    @property
    def halted(self) -> bool:
        return self._halted

    def reconcile(self, expected: ExpectedBrokerState) -> OperationsResult:
        discrepancies: list[str] = []
        try:
            actual = self._broker.get_account_snapshot()
            positions = reconcile_positions(expected.positions, actual.positions)
            discrepancies.extend(positions.discrepancies)
            if actual.cash != expected.cash:
                discrepancies.append("cash balance mismatch")
            if actual.equity != expected.equity:
                discrepancies.append("account equity mismatch")
            for expected_order in expected.orders:
                order_result = reconcile_order(
                    expected_order, self._broker.get_order(expected_order.client_order_id)
                )
                discrepancies.extend(order_result.discrepancies)
        except Exception:
            discrepancies.append("broker reconciliation unavailable")

        delivery: dict[str, bool] = {}
        if discrepancies:
            self._halted = True
            delivery = self._alerts.dispatch_critical(Alert(
                severity="critical",
                event="broker_reconciliation_failure",
                message="AMIS halted new risk due to broker reconciliation discrepancy",
            ))
        return OperationsResult(not discrepancies, self._halted, tuple(discrepancies), delivery)

    def acknowledge_recovery(self, *, operator_authorized: bool, reconciliation_clean: bool) -> None:
        if not operator_authorized or not reconciliation_clean:
            raise PermissionError("halt reset requires authorized operator and clean reconciliation")
        self._halted = False
