"""Enforce market observation integrity and record ingestion time.

Revision ID: 0004_market_data_integrity
Revises: 0003_multi_asset_market_data
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_market_data_integrity"
down_revision = "0003_multi_asset_market_data"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("market_observations") as batch:
        batch.add_column(
            sa.Column(
                "ingested_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            )
        )
        batch.create_check_constraint(
            "ck_observation_positive_prices",
            "open > 0 AND high > 0 AND low > 0 AND close > 0",
        )
        batch.create_check_constraint(
            "ck_observation_high_consistency",
            "high >= open AND high >= close AND high >= low",
        )
        batch.create_check_constraint(
            "ck_observation_low_consistency",
            "low <= open AND low <= close AND low <= high",
        )
        batch.create_check_constraint("ck_observation_nonnegative_volume", "volume >= 0")
        batch.create_check_constraint(
            "ck_observation_quality_range", "quality_score >= 0 AND quality_score <= 1"
        )
        batch.create_check_constraint(
            "ck_observation_contract_metadata",
            "(asset_class = 'future' AND expiry_date IS NOT NULL AND contract_multiplier IS NOT NULL) "
            "OR (asset_class <> 'future' AND expiry_date IS NULL AND contract_multiplier IS NULL)",
        )


def downgrade() -> None:
    with op.batch_alter_table("market_observations") as batch:
        batch.drop_constraint("ck_observation_contract_metadata", type_="check")
        batch.drop_constraint("ck_observation_quality_range", type_="check")
        batch.drop_constraint("ck_observation_nonnegative_volume", type_="check")
        batch.drop_constraint("ck_observation_low_consistency", type_="check")
        batch.drop_constraint("ck_observation_high_consistency", type_="check")
        batch.drop_constraint("ck_observation_positive_prices", type_="check")
        batch.drop_column("ingested_at")
