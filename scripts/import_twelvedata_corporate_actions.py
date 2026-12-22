from __future__ import annotations

import argparse
import json
import os

from amis.corporate_actions import ingest_corporate_actions
from amis.db import SessionLocal
from amis.provider_adapters import ProviderError, TwelveDataAdapter


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import Twelve Data split and dividend events for one instrument."
    )
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--asset-class", required=True, choices=("equity", "etf"))
    parser.add_argument("--venue", required=True)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and validate provider events without writing to the database.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    api_key = os.environ.get("TWELVE_DATA_API_KEY")
    if not api_key:
        raise SystemExit("TWELVE_DATA_API_KEY is required; set it in the runtime environment.")

    adapter = TwelveDataAdapter(api_key)
    try:
        splits = adapter.fetch_splits(args.symbol)
        dividends = adapter.fetch_dividends(args.symbol)
    except (ProviderError, ValueError) as exc:
        raise SystemExit(f"Corporate-action fetch failed: {exc}") from exc

    events = splits + dividends
    report: dict[str, object] = {
        "provider": "twelvedata",
        "symbol": args.symbol,
        "asset_class": args.asset_class,
        "venue": args.venue,
        "split_events_fetched": len(splits),
        "dividend_events_fetched": len(dividends),
        "dry_run": args.dry_run,
    }

    if not args.dry_run:
        with SessionLocal() as session:
            report["ingestion"] = ingest_corporate_actions(
                session,
                events,
                asset_class=args.asset_class,
                venue=args.venue,
            )

    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
