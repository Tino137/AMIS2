from datetime import datetime, timezone
from decimal import Decimal

import pytest

from amis.alerts import Alert, AlertDispatcher
from amis.execution import AccountSnapshot, BrokerPosition
from amis.operations import ExpectedBrokerState, OperationsController


class Sink:
    name = "test"
    def send(self, alert: Alert) -> bool:
        return True


class Broker:
    def __init__(self, cash: Decimal = Decimal("100")):
        self.cash = cash
    def get_account_snapshot(self) -> AccountSnapshot:
        return AccountSnapshot("paper", "USD", self.cash, Decimal("100"),
                               (BrokerPosition("SPY", Decimal("1"), Decimal("10")),),
                               datetime.now(timezone.utc))
    def get_order(self, client_order_id: str):
        return None


def test_cash_discrepancy_latches_halt() -> None:
    controller = OperationsController(Broker(Decimal("99")), AlertDispatcher((Sink(),)))
    expected = ExpectedBrokerState(
        (BrokerPosition("SPY", Decimal("1"), Decimal("10")),), tuple(),
        Decimal("100"), Decimal("100"),
    )
    result = controller.reconcile(expected)
    assert not result.healthy
    assert result.halted
    with pytest.raises(PermissionError):
        controller.acknowledge_recovery(operator_authorized=False, reconciliation_clean=True)
    controller.acknowledge_recovery(operator_authorized=True, reconciliation_clean=True)
    assert not controller.halted
