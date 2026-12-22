from amis.integrations import reconcile_with_broker
from amis.risk_controls import OrderStatus


def test_broker_reconciliation_fails_closed_without_adapter() -> None:
    result = reconcile_with_broker(None, {"order-1": OrderStatus.ACKNOWLEDGED})
    assert not result.healthy
    assert "block new risk" in result.reason


def test_broker_reconciliation_rejects_state_mismatch() -> None:
    class FakeBroker:
        def fetch_order_statuses(self, client_order_ids: list[str]) -> dict[str, OrderStatus]:
            return {"order-1": OrderStatus.FILLED}

    result = reconcile_with_broker(FakeBroker(), {"order-1": OrderStatus.ACKNOWLEDGED})
    assert not result.healthy
