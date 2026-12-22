"""Persist split and dividend events for point-in-time price validation.

Revision ID: 0006_corporate_actions
Revises: 0005_price_adjustment_provenance
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_corporate_actions"
down_revision = "0005_price_adjustment_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "corporate_actions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("asset_class", sa.String(length=20), nullable=False),
        sa.Column("venue", sa.String(length=80), nullable=False),
        sa.Column("symbol", sa.String(length=80), nullable=False),
        sa.Column("action_type", sa.String(length=12), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column("currency", sa.String(length=12), nullable=True),
        sa.Column("ratio", sa.Numeric(precision=20, scale=10), nullable=True),
        sa.Column("from_factor", sa.Numeric(precision=20, scale=10), nullable=True),
        sa.Column("to_factor", sa.Numeric(precision=20, scale=10), nullable=True),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("payment_date", sa.Date(), nullable=True),
        sa.Column("record_date", sa.Date(), nullable=True),
        sa.Column("declaration_date", sa.Date(), nullable=True),
        sa.Column("payout_type", sa.String(length=32), nullable=True),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "asset_class IN ('equity','etf')",
            name="ck_corporate_action_asset_class",
        ),
        sa.CheckConstraint(
            "action_type IN ('split','dividend')",
            name="ck_corporate_action_type",
        ),
        sa.CheckConstraint(
            "(action_type = 'split' AND ratio IS NOT NULL AND ratio > 0 "
            "AND from_factor IS NOT NULL AND from_factor > 0 "
            "AND to_factor IS NOT NULL AND to_factor > 0 "
            "AND amount IS NULL AND currency IS NULL) OR "
            "(action_type = 'dividend' AND amount IS NOT NULL AND amount >= 0 "
            "AND currency IS NOT NULL AND ratio IS NULL "
            "AND from_factor IS NULL AND to_factor IS NULL)",
            name="ck_corporate_action_semantics",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fingerprint", name="uq_corporate_action_fingerprint"),
    )
    op.create_index(
        "ix_corporate_action_symbol_date",
        "corporate_actions",
        ["asset_class", "venue", "symbol", "effective_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_corporate_action_symbol_date", table_name="corporate_actions")
    op.drop_table("corporate_actions")
