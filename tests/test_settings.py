from decimal import Decimal

import pytest

from amis.settings import get_settings


def test_production_rejects_common_api_key_placeholders(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AMIS_ENV", "production")
    monkeypatch.setenv("AMIS_API_KEY", "replace-with-a-unique-random-secret-at-least-16-chars")
    get_settings.cache_clear()
    try:
        with pytest.raises(ValueError, match="unique secret"):
            get_settings()
    finally:
        get_settings.cache_clear()


def test_production_accepts_non_placeholder_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AMIS_ENV", "production")
    monkeypatch.setenv("AMIS_API_KEY", "7f2b9a1c4d6e8f0a3b5c7d9e1f2a4b6c")
    get_settings.cache_clear()
    try:
        assert get_settings().environment == "production"
    finally:
        get_settings.cache_clear()


def test_risk_configuration_exposes_portfolio_limits() -> None:
    from amis.settings import load_risk_config

    config = load_risk_config()
    assert config.max_single_opportunity_risk_fraction == Decimal("0.0025")
    assert config.max_portfolio_risk_fraction == Decimal("0.01")
    assert config.max_gross_exposure_fraction == Decimal("0.25")
    assert config.max_single_allocation_fraction == Decimal("0.10")
    assert config.fractional_kelly == Decimal("0.50")
    assert config.ruin_floor_fraction == Decimal("0.50")
    assert config.max_leverage == Decimal("1.00")
