"""Add asset-class-aware market observations and discovery.

Revision ID: 0003_multi_asset_market_data
Revises: 0002_market_intelligence
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_multi_asset_market_data"
down_revision = "0002_market_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("market_observations") as batch:
        batch.add_column(sa.Column("asset_class", sa.String(length=20), nullable=False, server_default="unknown"))
        batch.add_column(sa.Column("venue", sa.String(length=80), nullable=False, server_default="UNKNOWN"))
        batch.add_column(sa.Column("timeframe", sa.String(length=12), nullable=False, server_default="1d"))
        batch.add_column(sa.Column("quote_currency", sa.String(length=12), nullable=True))
        batch.add_column(sa.Column("volume_type", sa.String(length=16), nullable=False, server_default="unknown"))
        batch.add_column(sa.Column("expiry_date", sa.Date(), nullable=True))
        batch.add_column(sa.Column("contract_multiplier", sa.Numeric(20, 8), nullable=True))
        batch.drop_constraint("uq_observation_source_symbol_time", type_="unique")
        batch.drop_index("ix_observation_symbol_time")
        batch.create_unique_constraint(
            "uq_observation_market_key",
            ["source", "asset_class", "venue", "symbol", "timeframe", "observed_at"],
        )
        batch.create_index(
            "ix_observation_asset_symbol_time",
            ["asset_class", "symbol", "timeframe", "observed_at"],
        )
        batch.create_check_constraint(
            "ck_observation_asset_class",
            "asset_class IN ('equity','forex','crypto','future','etf','index','commodity','unknown')",
        )
        batch.create_check_constraint(
            "ck_observation_volume_type",
            "volume_type IN ('shares','contracts','base','quote','tick','none','units','unknown')",
        )
        batch.create_check_constraint(
            "ck_observation_contract_multiplier",
            "contract_multiplier IS NULL OR contract_multiplier > 0",
        )

    with op.batch_alter_table("discovery_candidates") as batch:
        batch.add_column(sa.Column("asset_class", sa.String(length=20), nullable=False, server_default="unknown"))
        batch.add_column(sa.Column("venue", sa.String(length=80), nullable=False, server_default="UNKNOWN"))
        batch.add_column(sa.Column("timeframe", sa.String(length=12), nullable=False, server_default="1d"))


def downgrade() -> None:
    with op.batch_alter_table("discovery_candidates") as batch:
        batch.drop_column("timeframe")
        batch.drop_column("venue")
        batch.drop_column("asset_class")

    with op.batch_alter_table("market_observations") as batch:
        batch.drop_constraint("ck_observation_contract_multiplier", type_="check")
        batch.drop_constraint("ck_observation_volume_type", type_="check")
        batch.drop_constraint("ck_observation_asset_class", type_="check")
        batch.drop_index("ix_observation_asset_symbol_time")
        batch.drop_constraint("uq_observation_market_key", type_="unique")
        batch.drop_column("contract_multiplier")
        batch.drop_column("expiry_date")
        batch.drop_column("volume_type")
        batch.drop_column("quote_currency")
        batch.drop_column("timeframe")
        batch.drop_column("venue")
        batch.drop_column("asset_class")
        batch.create_unique_constraint(
            "uq_observation_source_symbol_time",
            ["source", "symbol", "observed_at"],
        )
        batch.create_index("ix_observation_symbol_time", ["symbol", "observed_at"])
