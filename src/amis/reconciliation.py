from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from .execution import AccountSnapshot, BrokerOrder, BrokerPosition


class ReconciliationBroker(Protocol):
    def get_account_snapshot(self) -> AccountSnapshot: ...
    def get_order(self, client_order_id: str) -> BrokerOrder | None: ...


@dataclass(frozen=True)
class ReconciliationResult:
    matched: bool
    discrepancies: tuple[str, ...]


def reconcile_positions(
    expected: tuple[BrokerPosition, ...],
    actual: tuple[BrokerPosition, ...],
    *,
    quantity_tolerance: Decimal = Decimal("0"),
) -> ReconciliationResult:
    if quantity_tolerance < 0:
        raise ValueError("quantity_tolerance cannot be negative")
    expected_map = {item.instrument_id: item.quantity for item in expected}
    actual_map = {item.instrument_id: item.quantity for item in actual}
    discrepancies: list[str] = []
    for instrument in sorted(set(expected_map) | set(actual_map)):
        delta = abs(expected_map.get(instrument, Decimal("0")) - actual_map.get(instrument, Decimal("0")))
        if delta > quantity_tolerance:
            discrepancies.append(f"position quantity mismatch: {instrument}")
    return ReconciliationResult(not discrepancies, tuple(discrepancies))


def reconcile_order(expected: BrokerOrder, actual: BrokerOrder | None) -> ReconciliationResult:
    if actual is None:
        return ReconciliationResult(False, ("broker order missing",))
    discrepancies: list[str] = []
    if expected.client_order_id != actual.client_order_id:
        discrepancies.append("client order identifier mismatch")
    if expected.status != actual.status:
        discrepancies.append("order status mismatch")
    if expected.filled_quantity != actual.filled_quantity:
        discrepancies.append("filled quantity mismatch")
    return ReconciliationResult(not discrepancies, tuple(discrepancies))
