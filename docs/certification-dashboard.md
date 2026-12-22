# AMIS Six-Gate Certification Dashboard

**Audit baseline:** 2026-12-22  
**Repository:** Tino137/AMIS2  
**Default branch:** main  
**Audited implementation ref:** engineering/risk-execution-combined  
**Audited implementation commit:** 48df8b7bd961821783403e349a8937d5a6bf4a72  
**Integration status:** PR #10 is open, draft, and unmerged; changes are not deployed.

This dashboard records evidence, not aspirations. A gate is PASS only when its acceptance criteria are met by reproducible evidence. Code presence and a green CI run are necessary but not sufficient. Live execution remains disabled.

## Gate status

| Gate | Current certification | Evidence required to pass |
|---|---|---|
| 1. Data Integrity | NOT CERTIFIED — licensed history and external evidence outstanding | Point-in-time source provenance; timestamp/timezone and clock checks; OHLCV and missing/duplicate/invalid record audit; stale/frozen feed and sequence-gap controls; independently reconciled corporate actions; exchange-specific futures rolls; actual historical coverage report. |
| 2. Research Validity | NOT CERTIFIED — historical evidence required | Reproducible research dataset and code; leakage controls; point-in-time universe and delisted-asset treatment; walk-forward and untouched holdout; parameter stability; multiple-testing control; calibration and uncertainty; reproducible metrics. |
| 3. Economic Viability | NOT CERTIFIED — no validated out-of-sample economics | Net EV after spread, commission, slippage, impact, funding and borrow; out-of-sample performance; realistic sizing; volatility scaling; correlation/factor and exposure controls; drawdown and ruin simulation; capital allocation and sensitivity analysis. |
| 4. Operational Safety | NOT CERTIFIED — integration/runtime evidence outstanding | One enforced execution gateway; durable idempotency/order ledger; fail-closed governor and halt integration; order lifecycle and broker reconciliation; independent alert acknowledgement; secret management; monitoring; backup/restore and rollback drills; runtime evidence. |
| 5. Paper Validation | NOT CERTIFIED — no sustained integrated paper evidence | Pre-registered acceptance criteria; repeatable end-to-end paper runs; realistic fills/costs; persistent positions/cash; reconciliation; restart/outage/failure recovery; stability and audit logs. |
| 6. Live Capital Review | BLOCKED | Gates 1–5 certified; independent quantitative/operational review; counterparty, product and broker due diligence; Zimbabwe residency, legal, regulatory and tax assessment; explicit human authorization. |

## Verified repository and CI evidence

- The default branch is `main`; current implementation is on `engineering/risk-execution-combined` in open draft PR #10.
- Push workflow run [51004881203](https://github.com/Tino137/AMIS2/actions/runs/51004881203) completed successfully for commit `48df8b7bd961821783403e349a8937d5a6bf4a72`.
- PR workflow run [51004888663](https://github.com/Tino137/AMIS2/actions/runs/51004888663) also completed all verification steps successfully for the same head commit.
- Verified steps: Gitleaks secret scan, Ruff, Mypy, pip-audit, PostgreSQL 16.16 connectivity, Alembic migrations through `0006_corporate_actions`, PostgreSQL custom-format backup/restore check, and the complete configured automated test suite including PostgreSQL integration.
- This CI environment is ephemeral. It does not prove a persistent production database, Supabase deployment, provider entitlement, broker connection, alert endpoint, or offsite production backup.
- pip-audit's earlier logs identified the local `amis` package as not published to PyPI and therefore not included in that package vulnerability scan; this is not a vulnerability finding, but it means pip-audit does not independently audit the local project itself.

## Confirmed implementation limitations from source inspection

1. The default execution runtime uses `UnavailablePortfolioStateProvider`; it intentionally rejects all orders until authoritative paper state and feed health are wired.
2. `ExecutionGateway` stores submitted intents/orders in process memory. Durable idempotency and crash-safe order recovery are not yet established.
3. `OperationsController` latches a reconciliation halt, but complete enforcement of that halt through every execution path has not yet been demonstrated.
4. Reconciliation currently compares position quantities, order status/fill quantity, cash and equity; persistent ledger recovery and complete broker/account reconciliation remain outstanding.
5. Alert delivery has HTTPS webhook primitives and a two-sink satisfaction helper, but actual independent destinations and end-to-end acknowledgement are not configured or verified.
6. Provider adapters and ingestion code exist, but provider credentials, entitlements, licensed historical coverage, independent source cross-checks and production feed operation are not evidenced.
7. Candidate scores are heuristic ranks, not calibrated probabilities or evidence of profitability. No complete walk-forward/holdout certification evidence has been produced.
8. The current audit tooling reports observed coverage and diagnostics; it cannot certify completeness without an expected instrument universe and venue/session calendars.

## Execution controls

- Research, paper and live environments must remain separate.
- Strategies may not hold broker credentials or submit directly to adapters.
- Missing/stale portfolio state, feed health, risk inputs, reconciliation or critical operational dependencies must reject new risk.
- No live credentials are to be requested, stored or activated during this certification programme.
- Do not promote a gate based on a later gate's implementation. Dependencies may be built early, but each gate retains its own acceptance criteria.
- Record exact commit, workflow run, job logs, test results and limitations for every certification decision.

## Gate 1 remediation record — current branch

The following data-integrity engineering work is implemented and covered by CI:

- Timeframe-aware latest-bar freshness checks prevent stale observations from generating actionable discovery candidates. Historical bars remain ingestible for research. SQLite timestamps are explicitly interpreted as UTC on read because SQLite drops timezone metadata after the input boundary has normalized timestamps to UTC.
- Market observations have database-level checks for positive prices, OHLC ordering, non-negative volume, quality-score bounds, futures contract metadata and allowed adjustment semantics.
- The market observation ingestion timestamp is stored as `ingested_at`, separately from market observation time.
- Equity/ETF observations carry `price_adjustment` provenance. Discovery fails closed unless the full feature window is explicitly split-adjusted or total-return-adjusted; unknown or raw adjustment semantics remain ingestible but cannot generate equity/ETF candidates.
- CSV, JSON REST and provider-bar ingestion preserve adjustment metadata. Candidate evidence records the adjustment method.
- A deterministic additive futures back-adjustment engine and authenticated API endpoint isolate source and timeframe, validate contract root/venue/currency/multiplier consistency, and reject rolls without same-timestamp overlap.
- A reproducible historical-data audit utility reports source/asset coverage, observation/ingestion ranges, quality flags, adjustment semantics, stale latest series, cross-source timestamp overlaps, and intraday gap candidates for calendar review.
- Twelve Data historical import now accepts bounded date windows, explicitly requests split-adjusted daily/weekly/monthly equity/ETF bars, requests unadjusted intraday bars in UTC, marks FX adjustment as not applicable, and fails closed at the provider's 5,000-bar response cap rather than silently accepting truncation.
- A credential-safe import command reads `TWELVE_DATA_API_KEY` from the runtime environment and can dry-run provider access before database writes.
- A corporate-action event model and `0006_corporate_actions` migration persist split ratios/factors and dividend ex-dates, amounts, currencies, payment/record/declaration dates and payout types with idempotent fingerprints.
- Twelve Data split and dividend adapters and a dedicated import command have been added. The database audit reports corporate-action counts and per-symbol event date coverage.
- FMP historical adjustment semantics remain `unknown` until independently verified; such records cannot qualify as adjusted equity/ETF research inputs.

### Automated verification added

- Provider tests cover UTC normalization, bounded date filters, outputsize omission for bounded windows, the 5,000-bar truncation guard, daily split-adjustment labels, intraday raw labels, FX non-applicable semantics, and Twelve Data split/dividend event parsing.
- Corporate-action persistence tests verify split-factor preservation and idempotent re-import.
- Data-audit tests verify corporate-action event counts alongside source provenance, cross-source overlaps, stale series and integrity summary output.
- Migration tests verify the new corporate-action table and current Alembic head.
- PostgreSQL integration verifies the corporate-action table is present after migration.

### Gate 1 evidence still missing

- No actual historical market dataset has been imported into the AMIS database. The data-audit command has **not** been run against a real licensed historical dataset.
- No Twelve Data API key or confirmed plan entitlement is configured in the repository or a runtime secret manager.
- Twelve Data's split and dividend endpoints require the Grow individual plan or Venture business plan and each endpoint costs 20 API credits per symbol. The Basic tier cannot complete the corporate-action evidence requirement. The currently displayed Grow entry price is USD 29/month, but no subscription has been purchased or authorized.
- Twelve Data individual plans are limited to internal use. If AMIS is used to serve external users/customers or for a business/professional use outside the applicable individual licence, obtain the appropriate business licence and exchange permissions first.
- Corporate-action records have not yet been imported or reconciled against an independent event source and raw-versus-adjusted price evidence.
- No second licensed historical provider has been connected for independent source cross-checks.
- No expected instrument universe and exchange/session calendars have been fixed, so expected bar coverage and missing-bar rates cannot yet be certified.
- No exchange-specific futures roll calendar or actual contract overlap history has been audited. The current splicer is deterministic, but must be validated against the selected market's contract specifications and source history.
- CI is not a substitute for a historical data audit or persistent production database audit.

**Certification decision remains NOT CERTIFIED.** Gate 1 engineering remediation and CI verification pass. Gate 1 itself remains blocked by actual licensed data, account entitlements, imported corporate-action events, independent source reconciliation, and a reproducible audit of real historical coverage and quality. Do not advance to Gate 2 until those acceptance criteria pass.

## Reproducible commands

Apply migrations:

```bash
AMIS_ENV=development PYTHONPATH=src python -m alembic upgrade head
```

Import one bounded historical symbol after setting `TWELVE_DATA_API_KEY` and `AMIS_DATABASE_URL` securely:

```bash
AMIS_ENV=development PYTHONPATH=src python scripts/import_twelvedata_history.py \
  --symbol AAPL --asset-class equity --venue NASDAQ --quote-currency USD \
  --timeframe 1d --start-date 2010-01-01 --end-date 2026-12-22 --dry-run
```

Import corporate actions (Grow or higher required):

```bash
PYTHONPATH=src python scripts/import_twelvedata_corporate_actions.py \
  --symbol AAPL --asset-class equity --venue NASDAQ --dry-run
```

After checking dry-run outputs and entitlements, remove `--dry-run` to persist. Then audit:

```bash
PYTHONPATH=src python scripts/audit_market_data.py > market-data-audit.json
```

A successful import alone is not a Gate 1 pass. The report must be reconciled to a declared universe, provider coverage, independent corporate-action evidence and exchange/session calendars.
