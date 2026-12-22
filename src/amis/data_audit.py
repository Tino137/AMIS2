from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .market_models import CorporateAction, MarketObservation
from .market_quality import observation_is_fresh


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        # SQLite drops timezone metadata; ingestion normalized this field to UTC.
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def audit_market_data(
    session: Session, *, now: datetime | None = None
) -> dict[str, Any]:
    """Produce a reproducible coverage, provenance and integrity audit of stored bars.

    Gap observations are diagnostics only. Confirming missing bars requires the
    correct venue/session calendar and an expected instrument universe.
    """
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None or reference.utcoffset() is None:
        raise ValueError("audit timestamp must be timezone-aware")
    reference = reference.astimezone(timezone.utc)

    rows = list(session.scalars(
        select(MarketObservation).order_by(
            MarketObservation.source,
            MarketObservation.asset_class,
            MarketObservation.venue,
            MarketObservation.symbol,
            MarketObservation.timeframe,
            MarketObservation.observed_at,
        )
    ))
    groups: dict[tuple[str, str, str, str, str], list[MarketObservation]] = defaultdict(list)
    cross_source: dict[tuple[str, str, str, str, datetime], set[str]] = defaultdict(set)
    source_counts: Counter[str] = Counter()
    asset_counts: Counter[str] = Counter()
    adjustment_counts: Counter[str] = Counter()
    quality_flag_counts: Counter[str] = Counter()
    invalid_ohlc = negative_volume = invalid_quality = future_timestamps = 0

    for row in rows:
        key = (row.source, row.asset_class, row.venue, row.symbol, row.timeframe)
        groups[key].append(row)
        source_counts[row.source] += 1
        asset_counts[row.asset_class] += 1
        adjustment_counts[row.price_adjustment] += 1
        for flag in row.quality_flags or []:
            quality_flag_counts[flag] += 1
        if row.high < max(row.open, row.close, row.low) or row.low > min(
            row.open, row.close, row.high
        ):
            invalid_ohlc += 1
        if row.volume < 0:
            negative_volume += 1
        if not Decimal("0") <= row.quality_score <= Decimal("1"):
            invalid_quality += 1
        observed = _utc(row.observed_at)
        if observed > reference:
            future_timestamps += 1
        cross_source[
            (row.asset_class, row.venue, row.symbol, row.timeframe, observed)
        ].add(row.source)

    actions = list(session.scalars(
        select(CorporateAction).order_by(
            CorporateAction.source,
            CorporateAction.asset_class,
            CorporateAction.venue,
            CorporateAction.symbol,
            CorporateAction.action_type,
            CorporateAction.effective_date,
        )
    ))
    action_counts: Counter[str] = Counter()
    action_groups: dict[tuple[str, str, str, str, str], list[CorporateAction]] = defaultdict(list)
    for action in actions:
        action_counts[action.action_type] += 1
        action_groups[
            (
                action.source,
                action.asset_class,
                action.venue,
                action.symbol,
                action.action_type,
            )
        ].append(action)

    action_reports = [
        {
            "source": source,
            "asset_class": asset_class,
            "venue": venue,
            "symbol": symbol,
            "action_type": action_type,
            "event_count": len(events),
            "first_effective_date": min(event.effective_date for event in events).isoformat(),
            "last_effective_date": max(event.effective_date for event in events).isoformat(),
        }
        for (source, asset_class, venue, symbol, action_type), events
        in sorted(action_groups.items())
    ]

    group_reports: list[dict[str, Any]] = []
    stale_latest = 0
    potential_intraday_gaps = 0
    for (source, asset_class, venue, symbol, timeframe), observations in sorted(groups.items()):
        ordered = sorted(observations, key=lambda item: _utc(item.observed_at))
        first = ordered[0]
        latest = ordered[-1]
        latest_at = _utc(latest.observed_at)
        fresh = observation_is_fresh(
            observed_at=latest_at, timeframe=timeframe, now=reference
        )
        if not fresh:
            stale_latest += 1
        intervals = [
            (_utc(ordered[index].observed_at) - _utc(ordered[index - 1].observed_at)).total_seconds()
            for index in range(1, len(ordered))
        ]
        # Report intraday gap candidates, not confirmed missing bars: session
        # calendars and trading halts must be applied before classifying them.
        expected_seconds = {
            "1m": 60, "5m": 300, "15m": 900, "30m": 1800,
            "1h": 3600, "4h": 14400,
        }.get(timeframe)
        gap_candidates = (
            sum(1 for gap in intervals if gap > expected_seconds * 1.5)
            if expected_seconds is not None else 0
        )
        potential_intraday_gaps += gap_candidates
        group_reports.append({
            "source": source,
            "asset_class": asset_class,
            "venue": venue,
            "symbol": symbol,
            "timeframe": timeframe,
            "records": len(ordered),
            "first_observed_at": _utc(first.observed_at).isoformat(),
            "last_observed_at": latest_at.isoformat(),
            "first_ingested_at": _utc(first.ingested_at).isoformat(),
            "last_ingested_at": _utc(latest.ingested_at).isoformat(),
            "latest_bar_fresh": fresh,
            "max_observed_gap_seconds": max(intervals, default=0),
            "intraday_gap_candidates_for_calendar_review": gap_candidates,
        })

    overlap_count = sum(1 for sources in cross_source.values() if len(sources) > 1)
    return {
        "audit_generated_at": reference.isoformat(),
        "record_count": len(rows),
        "instrument_series_count": len(groups),
        "source_counts": dict(sorted(source_counts.items())),
        "asset_class_counts": dict(sorted(asset_counts.items())),
        "price_adjustment_counts": dict(sorted(adjustment_counts.items())),
        "corporate_action_count": len(actions),
        "corporate_action_counts": dict(sorted(action_counts.items())),
        "corporate_action_series": action_reports,
        "quality_flag_counts": dict(sorted(quality_flag_counts.items())),
        "integrity_checks": {
            "invalid_ohlc_records": invalid_ohlc,
            "negative_volume_records": negative_volume,
            "out_of_range_quality_scores": invalid_quality,
            "future_observation_timestamps": future_timestamps,
            "latest_stale_series_count": stale_latest,
            "cross_source_same_timestamp_overlaps": overlap_count,
            "intraday_gap_candidates_requiring_calendar_review": potential_intraday_gaps,
        },
        "series": group_reports,
        "coverage_limitation": (
            "Completeness cannot be certified without an expected instrument universe, "
            "provider coverage specification, and exchange/session calendars. Gap candidates "
            "are not confirmed missing bars."
        ),
    }
