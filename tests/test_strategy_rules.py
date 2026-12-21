from decimal import Decimal

from amis.strategy_rules import build_momentum_trade_plan


def test_long_momentum_plan_has_atr_stop_and_take_profit() -> None:
    plan = build_momentum_trade_plan(
        {
            "data_quality_score": Decimal("0.98"),
            "regime": "trending",
            "momentum_z": Decimal("2.5"),
            "atr_14": Decimal("2"),
            "annualized_volatility": Decimal("0.20"),
            "last_close": Decimal("100"),
            "trend": "uptrend",
        }
    )
    assert plan is not None
    assert plan["direction"] == "LONG"
    assert plan["invalidation_price_reference"] == "96.0"
    assert plan["take_profit_price_reference"] == "106.0"
    assert plan["risk_reward_ratio"] == "1.5"
    assert plan["volatility_scale"] == "0.600000"
    assert plan["execution_mode"] == "paper_only"


def test_short_momentum_plan_reverses_stop_and_target() -> None:
    plan = build_momentum_trade_plan(
        {
            "data_quality_score": Decimal("0.98"),
            "regime": "trending",
            "momentum_z": Decimal("-2.0"),
            "atr_14": Decimal("2"),
            "annualized_volatility": Decimal("0.12"),
            "last_close": Decimal("100"),
            "trend": "downtrend",
        }
    )
    assert plan is not None
    assert plan["direction"] == "SHORT"
    assert plan["invalidation_price_reference"] == "104.0"
    assert plan["take_profit_price_reference"] == "94.0"


def test_trade_plan_fails_closed_without_atr_or_trend_confirmation() -> None:
    incomplete = {
        "data_quality_score": Decimal("0.98"),
        "regime": "trending",
        "momentum_z": Decimal("2.0"),
        "atr_14": None,
        "annualized_volatility": Decimal("0.20"),
        "last_close": Decimal("100"),
        "trend": "uptrend",
    }
    assert build_momentum_trade_plan(incomplete) is None
    incomplete["atr_14"] = Decimal("2")
    incomplete["regime"] = "high_volatility"
    assert build_momentum_trade_plan(incomplete) is None
