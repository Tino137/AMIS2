from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from .market_schemas import ObservationInput


@dataclass(frozen=True)
class QualityResult:
    score: Decimal
    flags: list[str]


def assess_observation(
    item: ObservationInput, now: datetime | None = None, stale_after_seconds: int = 86400
) -> QualityResult:
    now = now or datetime.now(timezone.utc)
    flags: list[str] = []
    if item.volume == 0 and item.volume_type != "none":
        flags.append("zero_volume")
    if item.observed_at > now:
        flags.append("future_timestamp")
    age = (now - item.observed_at).total_seconds()
    if age > stale_after_seconds:
        flags.append("stale_observation")
    if item.high / item.low > Decimal("100"):
        flags.append("extreme_intrabar_range")
    score = max(Decimal("0"), Decimal("1") - Decimal("0.25") * len(flags))
    return QualityResult(score=score.quantize(Decimal("0.000001")), flags=flags)


# Maximum age for a bar to be considered actionable. These limits include
# conservative market-closure grace for daily/weekly/monthly instruments.
# Historical observations remain ingestible; this gate only blocks stale signals.
_MAX_ACTIONABLE_AGE_SECONDS: dict[str, int] = {
    "1m": 180,
    "5m": 900,
    "15m": 2700,
    "30m": 5400,
    "1h": 10800,
    "4h": 43200,
    "1d": 5 * 86400,
    "1w": 14 * 86400,
    "1mo": 45 * 86400,
}


def observation_is_fresh(
    *, observed_at: datetime, timeframe: str, now: datetime | None = None
) -> bool:
    """Return whether the latest bar is recent enough to support a new signal.

    This is deliberately separate from ingestion quality: old historical bars
    are valid research data, but must never be mistaken for a live feed.
    """
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None or reference.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        return False
    max_age = _MAX_ACTIONABLE_AGE_SECONDS.get(timeframe)
    if max_age is None:
        return False
    age = (reference.astimezone(timezone.utc) -
           observed_at.astimezone(timezone.utc)).total_seconds()
    return 0 <= age <= max_age
