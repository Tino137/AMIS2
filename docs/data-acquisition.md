# AMIS historical market-data acquisition

## Selected primary source

Twelve Data is the initial primary source for the AMIS personal/internal-use pilot. Its current individual-plan page describes Basic as a free testing/side-project tier with 8 API credits per minute and 800 per day, while Grow starts at 55 API credits per minute and includes 20+ markets plus end-of-day global equities and ETFs. The currently displayed Grow entry price is USD 29/month when billed monthly. Confirm actual symbol, exchange, endpoint and historical-depth entitlement in the account before a bulk import.

The `/splits` and `/dividends` endpoints are Grow (individual) / Venture (business) and above, each costing 20 API credits per symbol. The Basic tier therefore cannot complete the corporate-action evidence requirement. At the currently displayed Grow entry tier (55 API credits/minute), a symbol requires 40 credits to retrieve both event histories. For an eight-symbol pilot, budget 320 credits for corporate actions, in addition to the OHLCV history requests. Do not upgrade or purchase without the account holder's explicit decision.

Official references:

- Plans and use rights: https://twelvedata.com/pricing
- Data-use terms: https://twelvedata.com/terms
- Historical date-range requests: https://support.twelvedata.com/en/articles/5214728-getting-historical-data
- Historical coverage by interval: https://support.twelvedata.com/en/articles/5656039-how-to-get-historical-prices
- Price-adjustment semantics: https://support.twelvedata.com/en/articles/5179064-are-the-prices-adjusted
- Dividends endpoint and response fields: https://twelvedata.com/docs/fundamentals/dividends
- Splits endpoint and response fields: https://twelvedata.com/docs/fundamentals/splits

The individual plans are for internal use; data must not be shown outside the user/team/systems covered by the plan. If AMIS is later offered to customers, users, clients, or the public, stop using an individual plan and obtain the appropriate business licence and exchange rights. Retention is subject to the active subscription and third-party provider restrictions. Re-check the current contract before production use.

FMP is not selected as the primary archive source. Its current individual terms restrict use to personal, non-business purposes and impose constraints on creating a standalone archive or dataset; its AI policy also restricts model-training uses. A separate written commercial agreement may be required if AMIS use expands beyond personal use.

## Adjustment semantics

The Twelve Data adapter explicitly requests split adjustment for daily, weekly and monthly equity/ETF bars. Its support documentation says those intervals are split-adjusted, while intraday bars are unadjusted. The adapter therefore labels daily equity/ETF observations `split_adjusted`, intraday equity/ETF observations `raw`, and FX observations `not_applicable`.

Split-adjusted prices are **not** total-return-adjusted prices. Dividend reinvestment, dividend-adjusted total returns, and corporate-action event-factor verification remain separate research/data tasks. Do not relabel this data as total-return-adjusted.

Daily date-only values are represented as UTC date labels in AMIS. Intraday requests explicitly ask the provider for UTC timestamps. Validate this convention against the provider's returned metadata and exchange session calendar before using intraday history in production research.

## Credential and database handling

- Set `TWELVE_DATA_API_KEY` in the local process environment or a secret manager. Never paste it into chat, commit it, or place it in a YAML file.
- Set `AMIS_DATABASE_URL` to the approved PostgreSQL/Supabase database DSN when importing into the shared AMIS database. Keep the DSN in a secret manager or local environment variable.
- Apply the current Alembic migrations before importing.
- Begin with `--dry-run` to verify provider access, symbol entitlement, returned dates and bar count without writing data.
- The import command sends bounded date ranges and fails closed if a response reaches the 5,000-bar provider cap. Split the requested range into smaller windows rather than accepting a possibly truncated response.
- Import each symbol with its explicit asset class, venue, quote currency and timeframe. Do not use a generic or guessed venue identifier.

## Import procedure

Install the PostgreSQL driver and project dependencies, then migrate:

```bash
python -m pip install -e '.[test,postgres]'
AMIS_ENV=development PYTHONPATH=src python -m alembic upgrade head
```

Example provider smoke test for a daily US equity:

```bash
export TWELVE_DATA_API_KEY='set-this-in-your-shell-or-secret-manager'
export AMIS_DATABASE_URL='postgresql+psycopg://...'
AMIS_ENV=development PYTHONPATH=src python scripts/import_twelvedata_history.py \
  --symbol AAPL --asset-class equity --venue NASDAQ --quote-currency USD \
  --timeframe 1d --start-date 2010-01-01 --end-date 2026-12-22 --dry-run
```

After checking the returned symbol, date range, adjustment label and bar count, rerun the same command without `--dry-run` to persist the observations. Repeat for each explicitly approved instrument. For FX, use `--asset-class forex`, `--venue FX`, and the pair's quote currency (for example, USD for EUR/USD).

For each equity/ETF, fetch and persist corporate-action events. The two endpoints require Grow or higher:

```bash
PYTHONPATH=src python scripts/import_twelvedata_corporate_actions.py \
  --symbol AAPL --asset-class equity --venue NASDAQ --dry-run
```

After verifying the event counts and dates, rerun without `--dry-run` to persist them. The importer stores split ratios/factors and dividend ex-dates, amounts, currencies, payment/record/declaration dates, and payout types. Re-running is idempotent.

Then run the database audit:

```bash
PYTHONPATH=src python scripts/audit_market_data.py > market-data-audit.json
```

The JSON report includes corporate-action event counts and per-symbol date coverage in addition to OHLCV provenance and integrity results.

Preserve the JSON output with the import manifest, provider plan/entitlement evidence, exact import command parameters, commit SHA and database snapshot identifier. The audit's intraday gap candidates still require an exchange/session calendar; they are not confirmed missing bars.

## Gate 1 acceptance evidence

Do not certify Gate 1 until all of the following are recorded:

1. Provider account plan and applicable internal-use/data-retention rights; Grow or higher is required for Twelve Data split/dividend events.
2. Successful authenticated dry-run for every configured symbol and timeframe.
3. Actual imported record counts and first/last observed timestamps per symbol.
4. Source, asset class, venue, timeframe, quote currency, adjustment semantics and ingestion timestamps persisted for every observation.
5. Split and dividend events persisted with source provenance, ex/effective dates and raw provider factors.
6. Duplicate, invalid OHLCV, future timestamp, stale-series, corporate-action coverage and cross-source overlap audit results.
7. Split adjustment factors reconciled against an independent event source and raw-versus-adjusted price evidence.
8. Expected bars reconciled against a defined instrument universe and exchange/session calendars.
9. Futures history and roll continuity separately verified before any futures series is admitted to research.

A successful import is not by itself a Gate 1 pass. Coverage, point-in-time integrity, corporate actions and instrument/session calendars must also be independently reconciled.
