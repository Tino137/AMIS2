from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Index,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db_base import Base


class MarketObservation(Base):
    __tablename__ = "market_observations"
    __table_args__ = (
        UniqueConstraint(
            "source",
            "asset_class",
            "venue",
            "symbol",
            "timeframe",
            "observed_at",
            name="uq_observation_market_key",
        ),
        Index(
            "ix_observation_asset_symbol_time",
            "asset_class",
            "symbol",
            "timeframe",
            "observed_at",
        ),
        CheckConstraint(
            "asset_class IN ('equity','forex','crypto','future','etf','index','commodity','unknown')",
            name="ck_observation_asset_class",
        ),
        CheckConstraint(
            "volume_type IN ('shares','contracts','base','quote','tick','none','units','unknown')",
            name="ck_observation_volume_type",
        ),
        CheckConstraint(
            "price_adjustment IN ('raw','split_adjusted','total_return_adjusted','not_applicable','unknown')",
            name="ck_observation_price_adjustment",
        ),
        CheckConstraint(
            "contract_multiplier IS NULL OR contract_multiplier > 0",
            name="ck_observation_contract_multiplier",
        ),
        CheckConstraint("open > 0 AND high > 0 AND low > 0 AND close > 0", name="ck_observation_positive_prices"),
        CheckConstraint("high >= open AND high >= close AND high >= low", name="ck_observation_high_consistency"),
        CheckConstraint("low <= open AND low <= close AND low <= high", name="ck_observation_low_consistency"),
        CheckConstraint("volume >= 0", name="ck_observation_nonnegative_volume"),
        CheckConstraint("quality_score >= 0 AND quality_score <= 1", name="ck_observation_quality_range"),
        CheckConstraint(
            "(asset_class = 'future' AND expiry_date IS NOT NULL AND contract_multiplier IS NOT NULL) "
            "OR (asset_class <> 'future' AND expiry_date IS NULL AND contract_multiplier IS NULL)",
            name="ck_observation_contract_metadata",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    venue: Mapped[str] = mapped_column(String(80), nullable=False, default="UNKNOWN")
    symbol: Mapped[str] = mapped_column(String(80), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(12), nullable=False, default="1d")
    quote_currency: Mapped[str | None] = mapped_column(String(12), nullable=True)
    volume_type: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    price_adjustment: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    contract_multiplier: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    open: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    volume: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    quality_score: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    quality_flags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )


class CorporateAction(Base):
    __tablename__ = "corporate_actions"
    __table_args__ = (
        UniqueConstraint("fingerprint", name="uq_corporate_action_fingerprint"),
        Index(
            "ix_corporate_action_symbol_date",
            "asset_class",
            "venue",
            "symbol",
            "effective_date",
        ),
        CheckConstraint("asset_class IN ('equity','etf')", name="ck_corporate_action_asset_class"),
        CheckConstraint("action_type IN ('split','dividend')", name="ck_corporate_action_type"),
        CheckConstraint(
            "(action_type = 'split' AND ratio IS NOT NULL AND ratio > 0 "
            "AND from_factor IS NOT NULL AND from_factor > 0 "
            "AND to_factor IS NOT NULL AND to_factor > 0 "
            "AND amount IS NULL AND currency IS NULL) OR "
            "(action_type = 'dividend' AND amount IS NOT NULL AND amount >= 0 "
            "AND currency IS NOT NULL AND ratio IS NULL "
            "AND from_factor IS NULL AND to_factor IS NULL)",
            name="ck_corporate_action_semantics",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(20), nullable=False)
    venue: Mapped[str] = mapped_column(String(80), nullable=False)
    symbol: Mapped[str] = mapped_column(String(80), nullable=False)
    action_type: Mapped[str] = mapped_column(String(12), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(12), nullable=True)
    ratio: Mapped[Decimal | None] = mapped_column(Numeric(20, 10), nullable=True)
    from_factor: Mapped[Decimal | None] = mapped_column(Numeric(20, 10), nullable=True)
    to_factor: Mapped[Decimal | None] = mapped_column(Numeric(20, 10), nullable=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    record_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    declaration_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    payout_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )


class DiscoveryCandidate(Base):
    __tablename__ = "discovery_candidates"
    __table_args__ = (
        UniqueConstraint("fingerprint", name="uq_discovery_fingerprint"),
        Index("ix_discovery_symbol_created", "symbol", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    venue: Mapped[str] = mapped_column(String(80), nullable=False, default="UNKNOWN")
    symbol: Mapped[str] = mapped_column(String(80), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(12), nullable=False, default="1d")
    strategy_id: Mapped[str] = mapped_column(String(80), nullable=False)
    direction: Mapped[str] = mapped_column(String(12), nullable=False)
    regime: Mapped[str] = mapped_column(String(40), nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    evidence: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
