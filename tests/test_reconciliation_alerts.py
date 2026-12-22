from decimal import Decimal

from amis.alerts import Alert, AlertDispatcher
from amis.execution import BrokerOrder, BrokerPosition, OrderStatus
from amis.reconciliation import reconcile_order, reconcile_positions


def test_position_mismatch_is_reported() -> None:
    result = reconcile_positions(
        (BrokerPosition("SPY", Decimal("2"), Decimal("100")),),
        (BrokerPosition("SPY", Decimal("1"), Decimal("100")),),
    )
    assert not result.matched
    assert result.discrepancies


def test_missing_broker_order_is_reported() -> None:
    expected = BrokerOrder("b1", "c1", OrderStatus.ACCEPTED)
    assert not reconcile_order(expected, None).matched


def test_critical_alert_requires_two_independent_acks() -> None:
    class Sink:
        def __init__(self, name: str, result: bool):
            self.name, self.result = name, result
        def send(self, alert: Alert) -> bool:
            return self.result
    dispatcher = AlertDispatcher((Sink("one", True), Sink("two", False)))
    results = dispatcher.dispatch_critical(Alert("critical", "risk_halt", "halt"))
    assert not dispatcher.delivery_satisfied(results)
