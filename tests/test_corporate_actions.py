from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from amis.corporate_actions import ingest_corporate_actions
from amis.db_base import Base
from amis.market_models import CorporateAction
from amis.provider_adapters import CorporateActionEvent


def test_corporate_action_ingestion_is_idempotent_and_preserves_factors() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    events = [
        CorporateActionEvent(
            provider="twelvedata",
            symbol="AAPL",
            action_type="split",
            effective_date=date(2020, 8, 31),
            ratio=Decimal("0.25"),
            from_factor=Decimal("4"),
            to_factor=Decimal("1"),
            description="4-for-1 split",
        ),
        CorporateActionEvent(
            provider="twelvedata",
            symbol="AAPL",
            action_type="dividend",
            effective_date=date(2021, 8, 6),
            amount=Decimal("0.22"),
            currency="USD",
            payment_date=date(2021, 8, 12),
            record_date=date(2021, 8, 9),
            declaration_date=date(2021, 7, 27),
            payout_type="regular",
        ),
    ]

    with Session(engine) as session:
        first = ingest_corporate_actions(
            session, events, asset_class="equity", venue="NASDAQ"
        )
        second = ingest_corporate_actions(
            session, events, asset_class="equity", venue="NASDAQ"
        )
        rows = list(session.scalars(select(CorporateAction).order_by(CorporateAction.action_type)))

    assert first == {"accepted": 2, "duplicates": 0}
    assert second == {"accepted": 0, "duplicates": 2}
    assert len(rows) == 2
    dividend = next(row for row in rows if row.action_type == "dividend")
    split = next(row for row in rows if row.action_type == "split")
    assert dividend.amount == Decimal("0.22")
    assert dividend.currency == "USD"
    assert dividend.effective_date == date(2021, 8, 6)
    assert split.ratio == Decimal("0.25")
    assert split.from_factor == Decimal("4")
    assert split.to_factor == Decimal("1")
    engine.dispose()
