# AMIS — Multi-asset Market Intelligence and Paper Execution Foundation

AMIS (Autonomous Market & Intelligence System) provides multi-asset OHLCV ingestion, data-quality controls, deterministic market features, research discovery, portfolio-risk authorization, and a fail-closed paper-execution architecture.

**Live trading is disabled.** The default execution runtime rejects orders until authoritative paper portfolio state and feed-health providers are configured. A green CI run does not establish a production deployment, provider entitlement, broker connection, or live-capital readiness.

## Scope and assumptions

- Python 3.12 or 3.13.
- SQLite for local development and automated tests.
- PostgreSQL 16 is the integration target exercised in GitHub Actions; production database deployment is not established by CI.
- Provider access requires operator-supplied credentials and applicable data entitlements. No historical market dataset or provider credentials are bundled.
- Candidate scores are deterministic heuristic ranks, not calibrated success probabilities or claims of profitability.
- Research, paper execution and live deployment are separate states. Live mode remains unavailable.

## Architecture

```text
CSV / HTTPS REST / provider adapters / authenticated ingestion API
                              |
                              v
             Schema + OHLCV + instrument validation
                              |
                              v
          Provenance + price-adjustment + quality controls
                              |
                              v
             Duplicate-safe persistence + audit fields
                              |
                              v
          Features -> regime classifier -> discovery rules
                              |
                              v
              Research candidate + evidence snapshot

Strategy intent -> mandatory execution gateway -> portfolio governor
                                             |
                                             v
                                  Paper broker adapter only
```

The portfolio governor and execution boundary are safety controls, not evidence that a strategy is profitable. Read `docs/execution-safety.md` and `docs/quant-risk-model.md`.

## Data integrity requirements

Every observation requires a source, instrument identity, timeframe, timezone-aware observation timestamp, valid OHLC values and volume semantics. Ingestion normalizes timestamps to UTC and records `ingested_at` separately from market observation time.

For equities and ETFs, `price_adjustment` must identify the series semantics:

- `split_adjusted`
- `total_return_adjusted`
- `raw`
- `unknown`

Raw or unknown adjustment semantics may be stored for audit, but equity/ETF discovery fails closed unless the full feature window is explicitly split-adjusted or total-return-adjusted. Do not relabel data without verifying the provider's adjustment methodology.

Futures observations require expiry and contract multiplier metadata. The continuous-series endpoint uses an explicit calendar roll rule and additive back-adjustment; it rejects rolls without same-timestamp contract overlap. Validate roll schedules against the exchange's contract specifications and source history before using the series in research.

## Installation

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[test]'
cp .env.example .env
```

Set `AMIS_API_KEY` to a private random value. Never commit `.env`. For PostgreSQL, install `python -m pip install -e '.[test,postgres]'` and set `AMIS_DATABASE_URL` to the database DSN. Keep database credentials in environment variables or a secret manager.

## Migrate, test and run

```bash
AMIS_ENV=development AMIS_DATABASE_URL=sqlite:///./amis.db AMIS_API_KEY='replace-with-a-private-random-secret' PYTHONPATH=src python -m alembic upgrade head
PYTHONPATH=src pytest -q
PYTHONPATH=src python -m compileall -q src tests migrations
AMIS_ENV=development AMIS_DATABASE_URL=sqlite:///./amis.db AMIS_API_KEY='replace-with-a-private-random-secret' PYTHONPATH=src python -m uvicorn amis.api:app --host 127.0.0.1 --port 8000
```

Verify `curl http://127.0.0.1:8000/health`. Authenticated endpoints require `X-AMIS-API-Key`. OpenAPI is available at `/openapi.json`.

## Market-data API

- `POST /v1/market/observations` — ingest 1–5,000 validated observations.
- `GET /v1/market/{symbol}/features?asset_class=...&venue=...&timeframe=...` — calculate instrument-consistent features and expose price-adjustment provenance.
- `GET /v1/market/futures/continuous/{root_symbol}?contract_symbols=...&contract_symbols=...&source=...&timeframe=1d` — build an overlap-verified additive back-adjusted futures series. All requested contracts must share the same source, timeframe, venue, quote currency and multiplier.
- `POST /v1/discovery/{symbol}?asset_class=...&venue=...&timeframe=...` — evaluate the available history. Stale latest bars and equity/ETF data with unknown or raw adjustment semantics do not generate candidates.
- `GET /v1/discovery?limit=50&offset=0` — list persisted discovery candidates.

The code includes CSV and HTTPS JSON ingestion, a bounded Twelve Data historical importer, split/dividend event ingestion, and an FMP adapter. Twelve Data daily equity/ETF bars are explicitly marked split-adjusted; intraday bars remain raw, and FX is marked not applicable. Split and dividend events are stored in `corporate_actions` with idempotent fingerprints and provider provenance; the data audit reports their coverage. The FMP adapter retains unknown adjustment semantics until independently verified. Twelve Data corporate-action endpoints require Grow or higher. Provider access, historical depth, licensing, data retention, symbol coverage and exchange entitlements must be confirmed before importing data. See `docs/data-acquisition.md` for the credential-safe import and Gate 1 evidence procedure. Provider adapter presence is not evidence of provider connectivity.

## Verification and limitations

The GitHub Actions workflow exercises Ruff, Mypy, dependency auditing, PostgreSQL 16 connectivity, Alembic migrations through `0006_corporate_actions`, an ephemeral PostgreSQL backup/restore check and the automated test suite. Those checks do not establish a persistent production database, offsite backup, deployed alert endpoint, live market feed or broker account.

The API rate limiter is process-local and requires a shared limiter before horizontally scaled public deployment. Historical coverage, corporate-action factors, exchange-specific futures rolls, walk-forward research and economic viability require real licensed datasets and separate evidence.

The six-gate certification ledger is maintained in `docs/certification-dashboard.md`. Run `PYTHONPATH=src python scripts/audit_market_data.py` to generate a reproducible database coverage/provenance report. Its gap candidates require venue-calendar review; it cannot certify expected coverage without a known universe and session calendar. AMIS must not advance a gate on code presence alone.
