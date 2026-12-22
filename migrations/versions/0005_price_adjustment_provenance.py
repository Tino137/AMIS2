"""Track price-adjustment semantics for market observations.

Revision ID: 0005_price_adjustment_provenance
Revises: 0004_market_data_integrity
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_price_adjustment_provenance"
down_revision = "0004_market_data_integrity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("market_observations") as batch:
        batch.add_column(
            sa.Column(
                "price_adjustment",
                sa.String(length=24),
                nullable=False,
                server_default="unknown",
            )
        )
        batch.create_check_constraint(
            "ck_observation_price_adjustment",
            "price_adjustment IN ('raw','split_adjusted','total_return_adjusted','not_applicable','unknown')",
        )


def downgrade() -> None:
    with op.batch_alter_table("market_observations") as batch:
        batch.drop_constraint("ck_observation_price_adjustment", type_="check")
        batch.drop_column("price_adjustment")
