from fastapi import FastAPI
from fastapi.testclient import TestClient

from amis.execution_api import router
from amis.execution_runtime import build_default_execution_gateway


def test_api_order_route_cannot_bypass_unconfigured_governor() -> None:
    app = FastAPI()
    app.state.execution_gateway = build_default_execution_gateway()
    app.include_router(router)
    response = TestClient(app).post("/v1/execution/orders", json={
        "strategy_id": "demo",
        "instrument_id": "EURUSD",
        "asset_class": "forex",
        "side": "buy",
        "quantity": "1",
        "order_type": "market",
        "idempotency_key": "test-idempotency-0001",
    })
    assert response.status_code == 409
    assert "governor" in response.json()["detail"]
