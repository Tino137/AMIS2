from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from .execution import ExecutionRejected, OrderIntent, OrderSide

router = APIRouter(prefix="/v1/execution", tags=["execution"])


class OrderIntentRequest(BaseModel):
    strategy_id: str = Field(min_length=1, max_length=100)
    instrument_id: str = Field(min_length=1, max_length=100)
    asset_class: str = Field(min_length=3, max_length=30)
    side: OrderSide
    quantity: Decimal = Field(gt=0)
    order_type: str = Field(pattern=r"^(market|limit)$")
    limit_price: Decimal | None = Field(default=None, gt=0)
    idempotency_key: str = Field(min_length=16, max_length=128)


class OrderResponse(BaseModel):
    broker_order_id: str
    client_order_id: str
    status: str


@router.post("/orders", response_model=OrderResponse, status_code=status.HTTP_202_ACCEPTED)
def submit_order(payload: OrderIntentRequest, request: Request) -> OrderResponse:
    gateway = getattr(request.app.state, "execution_gateway", None)
    if gateway is None:
        raise HTTPException(status_code=503, detail="execution gateway unavailable")
    intent = OrderIntent(
        strategy_id=payload.strategy_id,
        instrument_id=payload.instrument_id,
        asset_class=payload.asset_class,
        side=payload.side,
        quantity=payload.quantity,
        order_type=payload.order_type,
        limit_price=payload.limit_price,
        idempotency_key=payload.idempotency_key,
    )
    try:
        # Portfolio version is server-owned, never supplied by the strategy/client.
        order = gateway.submit(intent, portfolio_version="unconfigured")
    except ExecutionRejected as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return OrderResponse(
        broker_order_id=order.broker_order_id,
        client_order_id=order.client_order_id,
        status=order.status.value,
    )
