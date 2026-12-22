from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal


@dataclass(frozen=True)
class FuturesContractBar:
    contract_symbol: str
    expiry_date: date
    observed_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True)
class ContinuousFuturesBar:
    root_symbol: str
    active_contract: str
    observed_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    additive_back_adjustment: Decimal


@dataclass(frozen=True)
class ContractRoll:
    observed_at: datetime
    from_contract: str
    to_contract: str
    additive_gap: Decimal


def build_additively_back_adjusted_series(
    bars: list[FuturesContractBar],
    *,
    root_symbol: str,
    roll_days_before_expiry: int = 5,
) -> tuple[list[ContinuousFuturesBar], list[ContractRoll]]:
    """Build a deterministic front-contract series with overlap-verified roll gaps.

    The roll schedule is calendar-based and explicit. A roll is rejected unless
    both outgoing and incoming contracts have a bar at the roll timestamp. This
    prevents silently stitching incomparable prices or inventing an adjustment.
    Historical OHLC prices are shifted by the sum of later additive roll gaps;
    volume remains that of the selected active contract.
    """
    if not root_symbol or not root_symbol.strip():
        raise ValueError("root_symbol is required")
    if roll_days_before_expiry < 0 or roll_days_before_expiry > 60:
        raise ValueError("roll_days_before_expiry must be between 0 and 60")
    if not bars:
        return [], []

    by_time_contract: dict[datetime, dict[str, FuturesContractBar]] = {}
    expiry_by_contract: dict[str, date] = {}
    for bar in bars:
        if bar.observed_at.tzinfo is None or bar.observed_at.utcoffset() is None:
            raise ValueError("futures bar timestamps must be timezone-aware")
        if not bar.contract_symbol or bar.expiry_date <= bar.observed_at.date():
            raise ValueError("invalid contract identity or expired-contract observation")
        if any(value <= 0 for value in (bar.open, bar.high, bar.low, bar.close)):
            raise ValueError("futures prices must be positive")
        if bar.high < max(bar.open, bar.close, bar.low) or bar.low > min(
            bar.open, bar.close, bar.high
        ):
            raise ValueError("invalid futures OHLC ordering")
        if bar.volume < 0:
            raise ValueError("futures volume cannot be negative")
        expiry = expiry_by_contract.setdefault(bar.contract_symbol, bar.expiry_date)
        if expiry != bar.expiry_date:
            raise ValueError("contract expiry metadata changed within one contract")
        timestamp = bar.observed_at.astimezone(timezone.utc)
        contract_rows = by_time_contract.setdefault(timestamp, {})
        if bar.contract_symbol in contract_rows:
            raise ValueError("duplicate contract bar at timestamp")
        contract_rows[bar.contract_symbol] = bar

    selected: list[tuple[datetime, FuturesContractBar]] = []
    for timestamp in sorted(by_time_contract):
        rows = by_time_contract[timestamp]
        cutoff = timestamp.date() + timedelta(days=roll_days_before_expiry)
        eligible = [
            row for row in rows.values()
            if row.expiry_date > cutoff
        ]
        if not eligible:
            raise ValueError(f"no eligible futures contract at {timestamp.isoformat()}")
        active = min(eligible, key=lambda row: (row.expiry_date, row.contract_symbol))
        selected.append((timestamp, active))

    rolls: list[ContractRoll] = []
    for index in range(1, len(selected)):
        timestamp, current = selected[index]
        previous = selected[index - 1][1]
        if current.contract_symbol == previous.contract_symbol:
            continue
        overlap = by_time_contract[timestamp]
        outgoing = overlap.get(previous.contract_symbol)
        incoming = overlap.get(current.contract_symbol)
        if outgoing is None or incoming is None:
            raise ValueError(
                f"roll lacks same-timestamp overlap: {previous.contract_symbol} -> "
                f"{current.contract_symbol} at {timestamp.isoformat()}"
            )
        rolls.append(ContractRoll(
            observed_at=timestamp,
            from_contract=previous.contract_symbol,
            to_contract=current.contract_symbol,
            additive_gap=incoming.close - outgoing.close,
        ))

    result: list[ContinuousFuturesBar] = []
    for timestamp, active in selected:
        adjustment = sum(
            (roll.additive_gap for roll in rolls if timestamp < roll.observed_at),
            Decimal("0"),
        )
        result.append(ContinuousFuturesBar(
            root_symbol=root_symbol.strip().upper(),
            active_contract=active.contract_symbol,
            observed_at=timestamp,
            open=active.open + adjustment,
            high=active.high + adjustment,
            low=active.low + adjustment,
            close=active.close + adjustment,
            volume=active.volume,
            additive_back_adjustment=adjustment,
        ))
    return result, rolls
