# AMIS momentum strategy rules v0.3

## Status

This is a deterministic research signal specification for paper testing. It is not an evidence-backed profitable strategy. No live order path is enabled.

## Entry

A signal is eligible only when all conditions hold:

1. At least 14 valid bars are available for ATR.
2. Data quality score is at least 0.90.
3. The regime classifier reports trending, not unknown or high volatility.
4. Five-bar momentum z-score is at least +1.0 for a long, or at most -1.0 for a short.
5. Price trend agrees with the signal direction.

The signal is confirmed at the bar close. The earliest permissible entry is the next bar open; a backtest must not assume a fill at the signal close.

## Exit

For ATR(14) measured at signal time:

- Initial invalidation distance: 2 x ATR from actual fill price.
- Initial take-profit distance: 3 x ATR from actual fill price.
- Gross reward/risk ratio: 1.5 before costs.
- Time stop: exit after 20 bars if neither price exit has occurred.
- If both stop and target are touched within one OHLC bar and intrabar ordering is unknown, assume the stop executes first.

Absolute stop and target prices must be recalculated from the actual paper fill, not blindly copied from the signal-close reference.

## Volatility adjustment

Realized annualized volatility is calculated from per-bar returns and the asset-class/timeframe annualization schedule. The position risk multiplier is:

\[
v = \operatorname{clip}(\sigma_{target}/\sigma_{realized}, 0.25, 1)
\]

The current target annualized volatility is 12%. This is a conservative initial control parameter, not a calibrated optimum. Asset-class-specific targets may be required after out-of-sample validation.

## Exposure

- Maximum single-position notional allocation: 20% of equity.
- Maximum aggregate gross notional exposure: 80% of equity.
- Maximum single-position stop risk: 2% of equity.
- Maximum aggregate open stop risk: 10% of equity.
- New risk is blocked at the 15% portfolio drawdown circuit breaker.

The risk engine must calculate quantity from stop distance, contract multiplier, lot size, slippage and fees. A signal alone is never an order.

## Validation required before deployment

- Walk-forward tests with purging/embargo where overlapping labels exist.
- Separate training, validation and untouched test periods.
- Performance by asset class, venue, timeframe and volatility regime.
- Net returns after spread, fees, slippage, funding/borrow and roll costs.
- Benchmark against buy-and-hold and simple momentum baselines.
- Parameter stability and sensitivity analysis.
- Drawdown, expected shortfall, turnover, exposure and risk-of-ruin reporting.
- Paper execution with next-bar fills and adverse intrabar ordering.

Until these tests pass, strategy status remains research-only.
