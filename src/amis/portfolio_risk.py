from __future__ import annotations

import random
from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP


ZERO = Decimal(0)
ONE = Decimal(1)
SIX_PLACES = Decimal("0.000001")
EIGHT_PLACES = Decimal("0.00000001")


@dataclass(frozen=True)
class PositionSizingResult:
    quantity: Decimal
    notional: Decimal
    risk_amount: Decimal
    risk_fraction: Decimal
    accepted: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class DrawdownResult:
    maximum_drawdown: Decimal
    current_drawdown: Decimal
    peak_equity: Decimal
    current_equity: Decimal


@dataclass(frozen=True)
class RuinSimulationResult:
    probability_of_ruin: Decimal
    expected_max_drawdown: Decimal
    p95_max_drawdown: Decimal
    mean_terminal_equity_multiple: Decimal
    simulations: int
    trades_per_simulation: int
    seed: int


def volatility_scale(
    target_volatility: Decimal,
    realized_volatility: Decimal,
    min_scale: Decimal = Decimal("0.25"),
    max_scale: Decimal = ONE,
) -> Decimal:
    if target_volatility <= ZERO or realized_volatility <= ZERO:
        raise ValueError("target and realized volatility must be positive")
    if not ZERO < min_scale <= max_scale:
        raise ValueError("volatility scale bounds must satisfy 0 < min <= max")
    return max(min_scale, min(max_scale, target_volatility / realized_volatility)).quantize(
        SIX_PLACES, rounding=ROUND_HALF_UP
    )


def kelly_fraction(
    probability_win: Decimal,
    win_loss_ratio: Decimal,
    fraction: Decimal = Decimal("0.5"),
) -> Decimal:
    """Fractional Kelly stake; costs must already be reflected in the net payoff ratio."""
    if not ZERO <= probability_win <= ONE:
        raise ValueError("probability_win must be in [0, 1]")
    if win_loss_ratio <= ZERO:
        raise ValueError("win_loss_ratio must be positive")
    if not ZERO < fraction <= ONE:
        raise ValueError("fraction must be in (0, 1]")
    full_kelly = probability_win - (ONE - probability_win) / win_loss_ratio
    return max(ZERO, min(ONE, full_kelly * fraction)).quantize(
        SIX_PLACES, rounding=ROUND_HALF_UP
    )


def size_position(
    *,
    equity: Decimal,
    entry_price: Decimal,
    invalidation_price: Decimal,
    risk_fraction: Decimal,
    contract_multiplier: Decimal = ONE,
    lot_size: Decimal = ONE,
    max_notional_fraction: Decimal = Decimal("0.20"),
    volatility_multiplier: Decimal = ONE,
    slippage_per_unit: Decimal = ZERO,
    fees_per_unit: Decimal = ZERO,
) -> PositionSizingResult:
    reasons: list[str] = []
    if equity <= ZERO:
        raise ValueError("equity must be positive")
    if entry_price <= ZERO or invalidation_price <= ZERO:
        raise ValueError("entry and invalidation prices must be positive")
    if entry_price == invalidation_price:
        raise ValueError("entry and invalidation prices must differ")
    if contract_multiplier <= ZERO or lot_size <= ZERO:
        raise ValueError("contract_multiplier and lot_size must be positive")
    if not ZERO < risk_fraction <= ONE:
        raise ValueError("risk_fraction must be in (0, 1]")
    if not ZERO < max_notional_fraction <= ONE:
        raise ValueError("max_notional_fraction must be in (0, 1]")
    if not ZERO < volatility_multiplier <= ONE:
        raise ValueError("volatility_multiplier must be in (0, 1]")
    if slippage_per_unit < ZERO or fees_per_unit < ZERO:
        raise ValueError("slippage and fees cannot be negative")

    stop_distance = abs(entry_price - invalidation_price)
    risk_per_unit = stop_distance * contract_multiplier + slippage_per_unit + fees_per_unit
    risk_budget = equity * risk_fraction * volatility_multiplier
    raw_quantity = risk_budget / risk_per_unit
    exposure_cap = equity * max_notional_fraction
    notional_per_unit = entry_price * contract_multiplier
    quantity_cap = exposure_cap / notional_per_unit
    capped_quantity = min(raw_quantity, quantity_cap)
    quantity = (capped_quantity / lot_size).to_integral_value(rounding=ROUND_DOWN) * lot_size

    if quantity <= ZERO:
        reasons.append("risk budget or exposure cap is below the minimum tradable lot")
        return PositionSizingResult(ZERO, ZERO, ZERO, ZERO, False, tuple(reasons))

    notional = quantity * notional_per_unit
    risk_amount = quantity * risk_per_unit
    actual_risk_fraction = risk_amount / equity
    if notional > exposure_cap:
        reasons.append("position exceeds maximum notional exposure")
    if actual_risk_fraction > risk_fraction * volatility_multiplier:
        reasons.append("position exceeds risk budget")
    return PositionSizingResult(
        quantity=quantity,
        notional=notional.quantize(EIGHT_PLACES, rounding=ROUND_HALF_UP),
        risk_amount=risk_amount.quantize(EIGHT_PLACES, rounding=ROUND_HALF_UP),
        risk_fraction=actual_risk_fraction.quantize(SIX_PLACES, rounding=ROUND_HALF_UP),
        accepted=not reasons,
        reasons=tuple(reasons),
    )


def drawdown_statistics(equity_curve: list[Decimal]) -> DrawdownResult:
    if not equity_curve or any(value <= ZERO for value in equity_curve):
        raise ValueError("equity_curve must contain positive equity values")
    peak = equity_curve[0]
    maximum = ZERO
    for equity in equity_curve:
        peak = max(peak, equity)
        drawdown = ONE - equity / peak
        maximum = max(maximum, drawdown)
    current = equity_curve[-1]
    current_drawdown = ONE - current / peak
    return DrawdownResult(
        maximum_drawdown=maximum.quantize(SIX_PLACES, rounding=ROUND_HALF_UP),
        current_drawdown=current_drawdown.quantize(SIX_PLACES, rounding=ROUND_HALF_UP),
        peak_equity=peak,
        current_equity=current,
    )


def allocate_budget(
    total_budget: Decimal,
    weights: dict[str, Decimal],
    max_single_allocation: Decimal,
) -> dict[str, Decimal]:
    """Pro-rata allocation with iterative redistribution and a hard per-item cap."""
    if total_budget < ZERO:
        raise ValueError("total_budget cannot be negative")
    if not ZERO < max_single_allocation <= total_budget and total_budget > ZERO:
        raise ValueError("max_single_allocation must be positive and no greater than total_budget")
    if any(weight < ZERO for weight in weights.values()):
        raise ValueError("allocation weights cannot be negative")
    positive = {key: weight for key, weight in weights.items() if weight > ZERO}
    if not positive or total_budget == ZERO:
        return {key: ZERO for key in weights}

    allocation = {key: ZERO for key in weights}
    remaining = total_budget
    active = dict(positive)
    while active and remaining > ZERO:
        weight_total = sum(active.values(), ZERO)
        capped: list[str] = []
        proposed: dict[str, Decimal] = {}
        for key, weight in active.items():
            amount = remaining * weight / weight_total
            capacity = max_single_allocation - allocation[key]
            if amount >= capacity:
                proposed[key] = capacity
                capped.append(key)
            else:
                proposed[key] = amount
        if not capped:
            for key, amount in proposed.items():
                allocation[key] += amount
            remaining = ZERO
        else:
            distributed = ZERO
            for key in capped:
                amount = proposed[key]
                allocation[key] += amount
                distributed += amount
                active.pop(key)
            remaining -= distributed
    return {
        key: value.quantize(EIGHT_PLACES, rounding=ROUND_HALF_UP)
        for key, value in allocation.items()
    }


def simulate_risk_of_ruin(
    *,
    probability_win: Decimal,
    win_loss_ratio: Decimal,
    risk_fraction: Decimal,
    ruin_floor_fraction: Decimal = Decimal("0.20"),
    trades_per_simulation: int = 500,
    simulations: int = 5000,
    seed: int = 42,
) -> RuinSimulationResult:
    """Monte Carlo probability of equity breaching a defined floor.

    Assumes independent Bernoulli outcomes, fixed fractional risk per trade, and
    constant net win/loss payoff. It does not model correlation, gaps, regime shifts,
    liquidity failures or changing edge.
    """
    if not ZERO < probability_win < ONE:
        raise ValueError("probability_win must be in (0, 1)")
    if win_loss_ratio <= ZERO:
        raise ValueError("win_loss_ratio must be positive")
    if not ZERO < risk_fraction < ONE:
        raise ValueError("risk_fraction must be in (0, 1)")
    if not ZERO < ruin_floor_fraction < ONE:
        raise ValueError("ruin_floor_fraction must be in (0, 1)")
    if trades_per_simulation < 1 or not 1 <= simulations <= 100000:
        raise ValueError("invalid simulation size")

    rng = random.Random(seed)
    p_win = float(probability_win)
    win_factor = 1.0 + float(risk_fraction * win_loss_ratio)
    loss_factor = 1.0 - float(risk_fraction)
    ruin_floor = float(ruin_floor_fraction)
    ruin_count = 0
    drawdowns: list[float] = []
    terminal_equities: list[float] = []

    for _ in range(simulations):
        equity = 1.0
        peak = 1.0
        max_drawdown = 0.0
        ruined = False
        for _ in range(trades_per_simulation):
            equity *= win_factor if rng.random() < p_win else loss_factor
            peak = max(peak, equity)
            max_drawdown = max(max_drawdown, 1.0 - equity / peak)
            if equity <= ruin_floor:
                ruined = True
                break
        ruin_count += int(ruined)
        drawdowns.append(max_drawdown)
        terminal_equities.append(equity)

    drawdowns.sort()
    terminal_mean = sum(terminal_equities) / simulations
    p95_index = min(simulations - 1, int(0.95 * simulations))
    return RuinSimulationResult(
        probability_of_ruin=Decimal(ruin_count / simulations).quantize(
            SIX_PLACES, rounding=ROUND_HALF_UP
        ),
        expected_max_drawdown=Decimal(sum(drawdowns) / simulations).quantize(
            SIX_PLACES, rounding=ROUND_HALF_UP
        ),
        p95_max_drawdown=Decimal(drawdowns[p95_index]).quantize(
            SIX_PLACES, rounding=ROUND_HALF_UP
        ),
        mean_terminal_equity_multiple=Decimal(terminal_mean).quantize(
            EIGHT_PLACES, rounding=ROUND_HALF_UP
        ),
        simulations=simulations,
        trades_per_simulation=trades_per_simulation,
        seed=seed,
    )



def allocate_capital(
    *,
    equity: Decimal,
    reserve_fraction: Decimal,
    weights: dict[str, Decimal],
    max_single_allocation_fraction: Decimal,
) -> dict[str, Decimal]:
    if equity <= ZERO:
        raise ValueError("equity must be positive")
    if not ZERO <= reserve_fraction < ONE:
        raise ValueError("reserve_fraction must be in [0, 1)")
    if not ZERO < max_single_allocation_fraction <= ONE:
        raise ValueError("max_single_allocation_fraction must be in (0, 1]")
    investable = equity * (ONE - reserve_fraction)
    single_cap = equity * max_single_allocation_fraction
    return allocate_budget(investable, weights, single_cap)


def allocate_portfolio_risk_budget(
    *,
    equity: Decimal,
    weights: dict[str, Decimal],
    max_portfolio_risk_fraction: Decimal,
    max_single_risk_fraction: Decimal,
) -> dict[str, Decimal]:
    if equity <= ZERO:
        raise ValueError("equity must be positive")
    if not ZERO < max_single_risk_fraction <= max_portfolio_risk_fraction <= ONE:
        raise ValueError("risk fractions must satisfy 0 < single <= portfolio <= 1")
    return allocate_budget(
        equity * max_portfolio_risk_fraction,
        weights,
        equity * max_single_risk_fraction,
    )
