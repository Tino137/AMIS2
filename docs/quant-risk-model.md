# AMIS quantitative risk model v0.3

## Scope

This document defines the first deterministic portfolio-risk layer. It is a control model, not a claim of profitable strategy performance. All order execution remains paper-only until a separately validated execution adapter is approved.

## Expected value

For a binary trade outcome:

\[
EV = p_w W - p_l L - C
\]

where p_w and p_l are win/loss probabilities (p_w + p_l = 1), W is gross profit at the take-profit, L is loss at invalidation, and C is fees, spread, slippage and other execution costs. Inputs must be netted consistently; costs must not be deducted twice.

## Position sizing

Let equity be E, risk fraction be r, volatility scale be v, entry price P, invalidation price S, contract multiplier M, per-unit slippage s, and per-unit fees f.

\[
Q_{risk} = \frac{E r v}{|P-S|M+s+f}
\]

The notional cap is:

\[
Q_{notional} = \frac{E x_{max}}{PM}
\]

The executable quantity is the smaller quantity, rounded down to the instrument lot size. A position is rejected if the rounded quantity is below one lot. The notional cap is enforced independently of the stop-risk budget.

## Volatility scaling

\[
v = \operatorname{clip}\left(\frac{\sigma_{target}}{\sigma_{realized}}, v_{min}, 1\right)
\]

The first implementation only scales risk down when realized volatility exceeds target; it does not increase risk above the base risk budget.

## Kelly sizing

For net win/loss payoff ratio b and win probability p:

\[
f^* = p - \frac{1-p}{b}
\]

AMIS uses a configurable fractional Kelly multiplier and clips negative Kelly to zero. Kelly is a theoretical upper bound under its assumptions, not a default allocation mandate. The operational position size is still constrained by the stop-risk budget, lot size and gross-exposure cap.

## Drawdown and ruin

Peak-to-trough drawdown:

\[
DD_t = 1 - \frac{E_t}{\max_{s \le t} E_s}
\]

The Monte Carlo ruin estimate is the fraction of simulated paths whose equity falls below a configured floor of starting equity within the chosen trade horizon. The simulation assumes independent Bernoulli outcomes, constant win probability, constant payoff ratio and fixed fractional risk per trade.

It does not model correlated positions, changing edge, fat tails, market gaps, liquidity failure, exchange halts, funding/borrow costs or regime shifts. These are explicit model limitations; the estimate must not be interpreted as a calibrated real-world probability until those effects are modeled and validated.

## Portfolio controls

Initial configuration:

- Maximum single-position stop risk: 2% of equity.
- Maximum aggregate open stop risk: 10% of equity.
- Maximum gross notional exposure: 80% of equity.
- Maximum single allocation: 20% of equity.
- Maximum drawdown: 15%; reaching the limit blocks new risk.
- Maximum leverage: 1.0x.
- Fractional Kelly: 0.5.
- Target annualized volatility: 12%; minimum volatility scale: 0.25.

These are conservative engineering defaults for paper testing, not optimized parameters. They must be stress-tested and calibrated to the instrument universe, data frequency and execution costs.

## Failure modes and controls

| Failure mode | Control |
|---|---|
| Probability or payoff miscalibration | Walk-forward calibration and conservative confidence bounds |
| Stop gaps / slippage beyond modeled level | Stress slippage, gap scenarios and hard notional caps |
| Correlated positions | Add correlation-aware aggregate risk before portfolio scale-up |
| Stale or misclassified market data | Asset/venue/timeframe identity, quality gates and provenance |
| Volatility regime shift | Volatility scaling, drawdown circuit breaker and kill switch |
| Lot size / multiplier mismatch | Instrument metadata validation and size rejection |
| Provider or broker outage | Fail closed; no order submission on stale data or unknown state |

## Acceptance tests

- EV arithmetic is deterministic and costs are counted once.
- Position size never exceeds stop-risk or notional limits.
- Quantities round down to valid lot sizes.
- Volatility scaling is bounded.
- Drawdown calculations use running equity peaks.
- Monte Carlo output is reproducible for a fixed seed.
- Portfolio governor blocks new risk when drawdown, aggregate risk or gross exposure limits are breached.
