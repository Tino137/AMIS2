from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


AssetClass = Literal["equity", "forex", "crypto", "future", "etf", "index", "commodity"]
VolumeType = Literal["shares", "contracts", "base", "quote", "tick", "none", "units"]
PriceAdjustment = Literal["raw", "split_adjusted", "total_return_adjusted", "not_applicable", "unknown"]


class ObservationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_.:-]+$")
    asset_class: AssetClass
    venue: str = Field(default="UNKNOWN", min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.:-]+$")
    symbol: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._:/-]+$")
    timeframe: str = Field(default="1d", pattern=r"^(1m|5m|15m|30m|1h|4h|1d|1w|1mo)$")
    quote_currency: str | None = Field(default=None, min_length=3, max_length=12)
    volume_type: VolumeType
    price_adjustment: PriceAdjustment = "unknown"
    expiry_date: date | None = None
    contract_multiplier: Decimal | None = Field(default=None, gt=Decimal("0"))
    observed_at: datetime
    open: Decimal = Field(gt=0, max_digits=24, decimal_places=10)
    high: Decimal = Field(gt=0, max_digits=24, decimal_places=10)
    low: Decimal = Field(gt=0, max_digits=24, decimal_places=10)
    close: Decimal = Field(gt=0, max_digits=24, decimal_places=10)
    volume: Decimal = Field(ge=0, max_digits=28, decimal_places=10)

    @field_validator("observed_at")
    @classmethod
    def timezone_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include a timezone")
        return value.astimezone(timezone.utc)

    @field_validator("quote_currency")
    @classmethod
    def normalize_quote_currency(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None

    @model_validator(mode="after")
    def validate_instrument_semantics(self) -> "ObservationInput":
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("high must be >= open, close, and low")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("low must be <= open, close, and high")
        if self.asset_class in {"equity", "etf"} and self.price_adjustment == "not_applicable":
            raise ValueError("equities and ETFs require explicit price-adjustment semantics")
        if self.asset_class not in {"equity", "etf"} and self.price_adjustment in {"raw", "split_adjusted", "total_return_adjusted"}:
            raise ValueError("price-adjustment semantics apply only to equities and ETFs")
        if self.asset_class == "future" and (
            self.expiry_date is None or self.contract_multiplier is None
        ):
            raise ValueError("futures observations require expiry_date and contract_multiplier")
        if self.asset_class == "forex" and self.volume_type not in {"tick", "none"}:
            raise ValueError("forex volume_type must be tick or none")
        if self.asset_class in {"equity", "etf"} and self.volume_type not in {"shares", "none"}:
            raise ValueError("equity and ETF volume_type must be shares or none")
        if self.asset_class == "future" and self.volume_type not in {"contracts", "none"}:
            raise ValueError("futures volume_type must be contracts or none")
        if self.asset_class == "crypto" and self.volume_type not in {"base", "quote", "none"}:
            raise ValueError("crypto volume_type must be base, quote or none")
        if self.asset_class == "index" and self.volume_type != "none":
            raise ValueError("index volume_type must be none")
        if self.asset_class == "commodity" and self.volume_type not in {"units", "contracts", "none"}:
            raise ValueError("commodity volume_type must be units, contracts or none")
        if self.asset_class != "future" and (
            self.expiry_date is not None or self.contract_multiplier is not None
        ):
            raise ValueError("expiry_date and contract_multiplier are only valid for futures")
        if self.volume_type == "none" and self.volume != 0:
            raise ValueError("volume must be zero when volume_type is none")
        if self.asset_class != "index" and self.quote_currency is None:
            raise ValueError("quote_currency is required for this asset class")
        return self


class ObservationBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observations: list[ObservationInput] = Field(min_length=1, max_length=5000)


class ObservationIngestResponse(BaseModel):
    accepted: int
    duplicates: int
    rejected_quality: int
    observation_ids: list[str]


class FeatureResponse(BaseModel):
    symbol: str
    asset_class: str
    venue: str
    timeframe: str
    quote_currency: str | None
    volume_type: str
    price_adjustment: str
    count: int
    last_observed_at: datetime
    last_close: Decimal
    return_1: Decimal | None
    return_5: Decimal | None
    volatility: Decimal | None
    annualized_volatility: Decimal | None
    momentum_z: Decimal | None
    atr_14: Decimal | None
    average_volume: Decimal
    volume_change: Decimal | None
    trend: str
    regime: str
    data_quality_score: Decimal
    quality_flags: list[str]


class DiscoveryResponse(BaseModel):
    id: str
    symbol: str
    asset_class: str
    venue: str
    timeframe: str
    strategy_id: str
    direction: str
    regime: str
    score: Decimal
    evidence: dict[str, object]
    decision: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
