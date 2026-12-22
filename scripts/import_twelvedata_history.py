from __future__ import annotations

import argparse
import json
import os
from datetime import date

from amis.db import SessionLocal
from amis.provider_adapters import ProviderError, TwelveDataAdapter
from amis.provider_ingestion import ProviderAssetClass, ingest_provider_bars

TIMEFRAME_INTERVALS = {
    "1m": "1min",
    "5m": "5min",
    "15m": "15min",
    "30m": "30min",
    "1h": "1h",
    "4h": "4h",
    "1d": "1day",
    "1w": "1week",
    "1mo": "1month",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import a bounded Twelve Data history window into the AMIS database."
    )
    parser.add_argument("--symbol", required=True)
    parser.add_argument(
        "--asset-class", required=True, choices=("equity", "etf", "forex")
    )
    parser.add_argument("--venue", required=True)
    parser.add_argument("--quote-currency", required=True)
    parser.add_argument("--timeframe", required=True, choices=tuple(TIMEFRAME_INTERVALS))
    parser.add_argument("--start-date", required=True, type=date.fromisoformat)
    parser.add_argument("--end-date", required=True, type=date.fromisoformat)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and validate provider response shape without writing to the database.",
    )
    args = parser.parse_args()
    if args.start_date > args.end_date:
        parser.error("--start-date must not be after --end-date")
    return args


def main() -> None:
    args = parse_args()
    api_key = os.environ.get("TWELVE_DATA_API_KEY")
    if not api_key:
        raise SystemExit("TWELVE_DATA_API_KEY is required; set it in the runtime environment.")

    asset_class: ProviderAssetClass = args.asset_class
    adapter = TwelveDataAdapter(api_key)
    try:
        bars = adapter.fetch_bars(
            args.symbol,
            interval=TIMEFRAME_INTERVALS[args.timeframe],
            asset_class=asset_class,
            start_date=args.start_date,
            end_date=args.end_date,
        )
    except (ProviderError, ValueError) as exc:
        raise SystemExit(f"Historical fetch failed: {exc}") from exc

    if not bars:
        raise SystemExit("Provider returned no bars for the requested symbol/date range.")

    report: dict[str, object] = {
        "provider": "twelvedata",
        "symbol": args.symbol,
        "asset_class": asset_class,
        "venue": args.venue,
        "quote_currency": args.quote_currency,
        "timeframe": args.timeframe,
        "requested_start_date": args.start_date.isoformat(),
        "requested_end_date": args.end_date.isoformat(),
        "bars_fetched": len(bars),
        "first_observed_at": bars[0].timestamp.isoformat(),
        "last_observed_at": bars[-1].timestamp.isoformat(),
        "price_adjustment": bars[0].price_adjustment,
        "dry_run": args.dry_run,
    }

    if not args.dry_run:
        with SessionLocal() as session:
            result = ingest_provider_bars(
                session,
                bars,
                asset_class=asset_class,
                venue=args.venue,
                timeframe=args.timeframe,
                quote_currency=args.quote_currency,
            )
        report["ingestion"] = result.model_dump(mode="json")

    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
