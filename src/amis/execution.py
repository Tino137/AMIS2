from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Protocol


class ExecutionMode(StrEnum):
    PAPER_ONLY = "paper_only"
    LIVE_DISABLED = "live_disabled"


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TradeEconomics:
    probability_win: Decimal
    gross_win: Decimal
    probability_loss: Decimal
    gross_loss: Decimal
    spread: Decimal = Decimal("0")
    commission: Decimal = Decimal("0")
    slippage: Decimal = Decimal("0")
    funding: Decimal = Decimal("0")
    borrow: Decimal = Decimal("0")
    market_impact: Decimal = Decimal("0")


@dataclass(frozen=True)
class OrderIntent:
    strategy_id: str
    instrument_id: str
    asset_class: str
    side: OrderSide
    quantity: Decimal
    order_type: str
    limit_price: Decimal | None
    idempotency_key: str
    risk_amount: Decimal = Decimal("0")
    notional_amount: Decimal = Decimal("0")
    factor_exposures: tuple[tuple[str, Decimal], ...] = ()
    correlation_clusters: tuple[tuple[str, Decimal], ...] = ()
    economics: TradeEconomics | None = None

    def __post_init__(self) -> None:
        if not self.strategy_id or not self.instrument_id or not self.idempotency_key:
            raise ValueError("strategy, instrument and idempotency identifiers are required")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        if self.limit_price is not None and self.limit_price <= 0:
            raise ValueError("limit_price must be positive")
        if self.risk_amount < 0 or self.notional_amount < 0:
            raise ValueError("risk and notional amounts cannot be negative")
        if any(not key or value < 0 for key, value in self.factor_exposures + self.correlation_clusters):
            raise ValueError("factor and correlation exposures must have non-empty keys and non-negative amounts")


@dataclass(frozen=True)
class GovernorApproval:
    approval_id: str
    intent_digest: str
    portfolio_version: str
    issued_at: datetime
    expires_at: datetime
    max_quantity: Decimal
    max_notional: Decimal
    decision: str


@dataclass(frozen=True)
class BrokerOrder:
    broker_order_id: str
    client_order_id: str
    status: OrderStatus
    filled_quantity: Decimal = Decimal("0")
    average_fill_price: Decimal | None = None


@dataclass(frozen=True)
class BrokerPosition:
    instrument_id: str
    quantity: Decimal
    average_price: Decimal


@dataclass(frozen=True)
class AccountSnapshot:
    account_id: str
    currency: str
    cash: Decimal
    equity: Decimal
    positions: tuple[BrokerPosition, ...]
    observed_at: datetime


class PortfolioGovernor(Protocol):
    def authorize(self, intent: OrderIntent, portfolio_version: str) -> GovernorApproval: ...


class BrokerAdapter(Protocol):
    name: str

    def submit_order(self, intent: OrderIntent, client_order_id: str) -> BrokerOrder: ...
    def get_order(self, client_order_id: str) -> BrokerOrder | None: ...
    def get_account_snapshot(self) -> AccountSnapshot: ...
    def cancel_order(self, broker_order_id: str) -> BrokerOrder: ...


def intent_digest(intent: OrderIntent) -> str:
    payload = {
        "strategy_id": intent.strategy_id,
        "instrument_id": intent.instrument_id,
        "asset_class": intent.asset_class,
        "side": intent.side.value,
        "quantity": str(intent.quantity),
        "order_type": intent.order_type,
        "limit_price": str(intent.limit_price) if intent.limit_price is not None else None,
        "idempotency_key": intent.idempotency_key,
        "risk_amount": str(intent.risk_amount),
        "notional_amount": str(intent.notional_amount),
        "factor_exposures": [(key, str(value)) for key, value in intent.factor_exposures],
        "correlation_clusters": [(key, str(value)) for key, value in intent.correlation_clusters],
        "economics": (
            {name: str(value) for name, value in asdict(intent.economics).items()}
            if intent.economics is not None else None
        ),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


class ExecutionRejected(RuntimeError):
    pass


class ExecutionGateway:
    """The sole application entry point for order submission.

    Live mode is intentionally unavailable in this release. Strategies receive this
    gateway, never a broker adapter. The gateway fails closed on every missing,
    expired, mismatched or insufficient approval.
    """

    def __init__(
        self,
        governor: PortfolioGovernor,
        broker: BrokerAdapter,
        *,
        mode: ExecutionMode = ExecutionMode.PAPER_ONLY,
        approval_max_age_seconds: int = 15,
    ) -> None:
        if mode is not ExecutionMode.PAPER_ONLY:
            raise ValueError("live execution is disabled in this build")
        if approval_max_age_seconds < 1:
            raise ValueError("approval_max_age_seconds must be positive")
        self._governor = governor
        self._broker = broker
        self._mode = mode
        self._approval_max_age = timedelta(seconds=approval_max_age_seconds)
        self._submitted: dict[str, BrokerOrder] = {}
        self._submitted_intents: dict[str, str] = {}

    def submit(self, intent: OrderIntent, *, portfolio_version: str) -> BrokerOrder:
        if self._mode is not ExecutionMode.PAPER_ONLY:
            raise ExecutionRejected("execution mode is not paper-only")
        digest = intent_digest(intent)
        existing = self._submitted.get(intent.idempotency_key)
        if existing is not None:
            if self._submitted_intents.get(intent.idempotency_key) != digest:
                raise ExecutionRejected("idempotency key was reused for a different order intent")
            return existing

        # A broker-side order without a durable local intent ledger is ambiguous.
        # Never blindly treat it as a replay or submit another order.
        broker_existing = self._broker.get_order(intent.idempotency_key)
        if broker_existing is not None:
            raise ExecutionRejected("existing broker order requires reconciliation before retry")

        try:
            approval = self._governor.authorize(intent, portfolio_version)
        except Exception as exc:
            raise ExecutionRejected("portfolio governor unavailable; order rejected") from exc

        now = datetime.now(timezone.utc)
        if approval.decision != "approved":
            raise ExecutionRejected("portfolio governor rejected order")
        if approval.intent_digest != intent_digest(intent):
            raise ExecutionRejected("governor approval does not match order intent")
        if approval.portfolio_version != portfolio_version:
            raise ExecutionRejected("portfolio changed after governor evaluation")
        if approval.issued_at.tzinfo is None or approval.expires_at.tzinfo is None:
            raise ExecutionRejected("governor approval timestamps must be timezone-aware")
        if approval.issued_at > now or approval.expires_at <= now:
            raise ExecutionRejected("governor approval is not currently valid")
        if now - approval.issued_at > self._approval_max_age:
            raise ExecutionRejected("governor approval is stale")
        if intent.quantity > approval.max_quantity:
            raise ExecutionRejected("order quantity exceeds governor approval")
        if intent.notional_amount > approval.max_notional:
            raise ExecutionRejected("order notional exceeds governor approval")
        if intent.limit_price is not None and intent.quantity * intent.limit_price > approval.max_notional:
            raise ExecutionRejected("limit-price notional exceeds governor approval")

        order = self._broker.submit_order(intent, intent.idempotency_key)
        self._submitted[intent.idempotency_key] = order
        self._submitted_intents[intent.idempotency_key] = digest
        return order


class PaperBroker:
    """Deterministic in-memory broker for integration and failure-path testing."""

    name = "amis-paper"

    def __init__(self, snapshot: AccountSnapshot) -> None:
        self._snapshot = snapshot
        self._orders: dict[str, BrokerOrder] = {}
        self.submit_count = 0

    def submit_order(self, intent: OrderIntent, client_order_id: str) -> BrokerOrder:
        existing = self._orders.get(client_order_id)
        if existing is not None:
            return existing
        self.submit_count += 1
        order = BrokerOrder(
            broker_order_id=str(uuid.uuid4()),
            client_order_id=client_order_id,
            status=OrderStatus.ACCEPTED,
        )
        self._orders[client_order_id] = order
        return order

    def get_order(self, client_order_id: str) -> BrokerOrder | None:
        return self._orders.get(client_order_id)

    def get_account_snapshot(self) -> AccountSnapshot:
        return self._snapshot

    def cancel_order(self, broker_order_id: str) -> BrokerOrder:
        for key, order in self._orders.items():
            if order.broker_order_id == broker_order_id:
                cancelled = BrokerOrder(
                    order.broker_order_id, order.client_order_id, OrderStatus.CANCELLED,
                    order.filled_quantity, order.average_fill_price,
                )
                self._orders[key] = cancelled
                return cancelled
        raise KeyError("broker order not found")
