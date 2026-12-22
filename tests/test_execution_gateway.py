from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from amis.execution import (
    AccountSnapshot, ExecutionGateway, ExecutionRejected, GovernorApproval,
    OrderIntent, OrderSide, PaperBroker, intent_digest,
)


class AllowGovernor:
    def authorize(self, intent: OrderIntent, portfolio_version: str) -> GovernorApproval:
        now = datetime.now(timezone.utc)
        return GovernorApproval("approval-1", intent_digest(intent), portfolio_version, now,
                                now + timedelta(seconds=10), Decimal("10"),
                                Decimal("100000"), "approved")


class DenyGovernor:
    def authorize(self, intent: OrderIntent, portfolio_version: str) -> GovernorApproval:
        now = datetime.now(timezone.utc)
        return GovernorApproval("approval-2", intent_digest(intent), portfolio_version, now,
                                now + timedelta(seconds=10), Decimal("10"),
                                Decimal("100000"), "rejected")


def make_intent() -> OrderIntent:
    return OrderIntent("strategy-a", "EURUSD", "forex", OrderSide.BUY, Decimal("1"),
                       "market", None, "idempotency-key-0001")


def make_broker() -> PaperBroker:
    return PaperBroker(AccountSnapshot("paper", "USD", Decimal("1000"), Decimal("1000"),
                                       tuple(), datetime.now(timezone.utc)))


def test_order_requires_governor_approval() -> None:
    paper = make_broker()
    with pytest.raises(ExecutionRejected):
        ExecutionGateway(DenyGovernor(), paper).submit(make_intent(), portfolio_version="v1")
    assert paper.submit_count == 0


def test_approved_order_is_submitted_once() -> None:
    paper = make_broker()
    gateway = ExecutionGateway(AllowGovernor(), paper)
    first = gateway.submit(make_intent(), portfolio_version="v1")
    second = gateway.submit(make_intent(), portfolio_version="v1")
    assert first == second
    assert paper.submit_count == 1


def test_governor_exception_fails_closed() -> None:
    class Broken:
        def authorize(self, intent: OrderIntent, portfolio_version: str) -> GovernorApproval:
            raise RuntimeError("unavailable")
    paper = make_broker()
    with pytest.raises(ExecutionRejected):
        ExecutionGateway(Broken(), paper).submit(make_intent(), portfolio_version="v1")
    assert paper.submit_count == 0


def test_mismatched_approval_fails_closed() -> None:
    class Mismatch:
        def authorize(self, intent: OrderIntent, portfolio_version: str) -> GovernorApproval:
            now = datetime.now(timezone.utc)
            return GovernorApproval("x", "wrong-digest", portfolio_version, now,
                                    now + timedelta(seconds=5), Decimal("10"),
                                    Decimal("10000"), "approved")
    paper = make_broker()
    with pytest.raises(ExecutionRejected):
        ExecutionGateway(Mismatch(), paper).submit(make_intent(), portfolio_version="v1")
    assert paper.submit_count == 0


def test_expired_approval_fails_closed() -> None:
    class Expired:
        def authorize(self, intent: OrderIntent, portfolio_version: str) -> GovernorApproval:
            now = datetime.now(timezone.utc)
            return GovernorApproval("x", intent_digest(intent), portfolio_version,
                                    now - timedelta(seconds=20), now - timedelta(seconds=1),
                                    Decimal("10"), Decimal("10000"), "approved")
    paper = make_broker()
    with pytest.raises(ExecutionRejected):
        ExecutionGateway(Expired(), paper).submit(make_intent(), portfolio_version="v1")
    assert paper.submit_count == 0


def test_live_mode_cannot_be_constructed() -> None:
    from amis.execution import ExecutionMode
    with pytest.raises(ValueError):
        ExecutionGateway(AllowGovernor(), make_broker(), mode=ExecutionMode.LIVE_DISABLED)

def test_idempotency_key_cannot_be_reused_for_different_intent() -> None:
    paper = make_broker()
    gateway = ExecutionGateway(AllowGovernor(), paper)
    first = make_intent()
    gateway.submit(first, portfolio_version="v1")
    conflicting = OrderIntent(
        first.strategy_id, first.instrument_id, first.asset_class, first.side,
        Decimal("2"), first.order_type, first.limit_price, first.idempotency_key,
    )
    with pytest.raises(ExecutionRejected, match="reused"):
        gateway.submit(conflicting, portfolio_version="v1")
    assert paper.submit_count == 1
