from __future__ import annotations

import hashlib
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .market_models import CorporateAction
from .provider_adapters import CorporateActionEvent

CorporateActionAssetClass = Literal["equity", "etf"]


def _fingerprint(
    event: CorporateActionEvent, *, asset_class: str, venue: str
) -> str:
    fields = (
        event.provider,
        asset_class,
        venue,
        event.symbol,
        event.action_type,
        event.effective_date.isoformat(),
        str(event.amount) if event.amount is not None else "",
        event.currency or "",
        str(event.ratio) if event.ratio is not None else "",
        str(event.from_factor) if event.from_factor is not None else "",
        str(event.to_factor) if event.to_factor is not None else "",
        event.description or "",
        event.payment_date.isoformat() if event.payment_date is not None else "",
        event.record_date.isoformat() if event.record_date is not None else "",
        event.declaration_date.isoformat() if event.declaration_date is not None else "",
        event.payout_type or "",
    )
    return hashlib.sha256("|".join(fields).encode("utf-8")).hexdigest()


def ingest_corporate_actions(
    session: Session,
    events: list[CorporateActionEvent],
    *,
    asset_class: CorporateActionAssetClass,
    venue: str,
) -> dict[str, int]:
    """Persist normalized corporate actions idempotently with provider provenance."""
    existing = set(session.scalars(select(CorporateAction.fingerprint)))
    accepted = duplicates = 0
    for event in events:
        fingerprint = _fingerprint(event, asset_class=asset_class, venue=venue)
        if fingerprint in existing:
            duplicates += 1
            continue
        session.add(
            CorporateAction(
                fingerprint=fingerprint,
                source=event.provider,
                asset_class=asset_class,
                venue=venue,
                symbol=event.symbol,
                action_type=event.action_type,
                effective_date=event.effective_date,
                amount=event.amount,
                currency=event.currency,
                ratio=event.ratio,
                from_factor=event.from_factor,
                to_factor=event.to_factor,
                description=event.description,
                payment_date=event.payment_date,
                record_date=event.record_date,
                declaration_date=event.declaration_date,
                payout_type=event.payout_type,
            )
        )
        existing.add(fingerprint)
        accepted += 1
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise
    return {"accepted": accepted, "duplicates": duplicates}
