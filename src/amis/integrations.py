from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Protocol
from urllib.request import Request, urlopen

from .risk_controls import OrderStatus

logger = logging.getLogger(__name__)


class BrokerReconciliationAdapter(Protocol):
    def fetch_order_statuses(self, client_order_ids: list[str]) -> dict[str, OrderStatus]: ...


@dataclass(frozen=True)
class ReconciliationResult:
    healthy: bool
    reason: str


def reconcile_with_broker(
    adapter: BrokerReconciliationAdapter | None,
    local_orders: dict[str, OrderStatus],
) -> ReconciliationResult:
    if adapter is None:
        return ReconciliationResult(False, "broker adapter not configured; block new risk")
    try:
        remote = adapter.fetch_order_statuses(list(local_orders))
    except Exception:
        logger.exception("broker reconciliation failed")
        return ReconciliationResult(False, "broker reconciliation unavailable; block new risk")
    if remote != local_orders:
        return ReconciliationResult(False, "broker/local order mismatch; block new risk")
    return ReconciliationResult(True, "broker and local order states reconciled")


def send_critical_alert(message: str) -> bool:
    endpoint = os.getenv("AMIS_ALERT_WEBHOOK_URL", "")
    if not endpoint.startswith("https://") or not message.strip():
        logger.critical("alert delivery unavailable; message=%s", message[:500])
        return False
    request = Request(endpoint, data=json.dumps({"text": message[:4000]}).encode(),
                      headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(request, timeout=5) as response:
            status = int(response.status)
            return 200 <= status < 300
    except OSError:
        logger.exception("critical alert delivery failed")
        return False
