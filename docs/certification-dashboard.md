# AMIS Six-Gate Certification Dashboard

**Audit baseline:** 2026-12-22  
**Repository:** Tino137/AMIS2  
**Default branch:** main  
**Audited implementation ref:** engineering/risk-execution-combined  
**Audited implementation commit:** bc6ea758baa87f828a72b4df0176abc327dc261a  
**Integration status:** PR #10 is open and targets main; its changes are not yet merged.

This dashboard records evidence, not aspirations. A gate is PASS only when its acceptance criteria are met by reproducible evidence. Code presence and a green CI run are necessary but not sufficient. Live execution remains disabled.

## Gate status

| Gate | Current certification | Evidence required to pass |
|---|---|---|
| 1. Data Integrity | NOT CERTIFIED — audit/remediation required | Point-in-time source provenance; timestamp/timezone and clock checks; OHLCV and missing/duplicate/invalid record audit; stale/frozen feed and sequence-gap controls; corporate-action and futures-roll continuity; database constraints and historical coverage report. |
| 2. Research Validity | NOT CERTIFIED — audit/remediation required | Reproducible research dataset and code; leakage controls; point-in-time universe and delisted-asset treatment; walk-forward and untouched holdout; parameter stability; multiple-testing control; calibration and uncertainty; reproducible metrics. |
| 3. Economic Viability | NOT CERTIFIED — audit/remediation required | Net EV after spread, commission, slippage, impact, funding and borrow; out-of-sample performance; realistic sizing; volatility scaling; correlation/factor and exposure controls; drawdown and ruin simulation; capital allocation and sensitivity analysis. |
| 4. Operational Safety | NOT CERTIFIED — integration/runtime evidence outstanding | One enforced execution gateway; durable idempotency/order ledger; fail-closed governor and halt integration; order lifecycle and broker reconciliation; independent alert acknowledgement; secret management; monitoring; backup/restore and rollback drills; runtime evidence. |
| 5. Paper Validation | NOT CERTIFIED — no sustained integrated paper evidence | Pre-registered acceptance criteria; repeatable end-to-end paper runs; realistic fills/costs; persistent positions/cash; reconciliation; restart/outage/failure recovery; stability and audit logs. |
| 6. Live Capital Review | BLOCKED | Gates 1–5 certified; independent quantitative/operational review; counterparty, product and broker due diligence; Zimbabwe residency, legal, regulatory and tax assessment; explicit human authorization. |

## Verified repository and CI evidence

- The default branch is `main`; the latest consolidated execution/governor work is on `engineering/risk-execution-combined` in open PR #10.
- GitHub Actions run `50994363957` completed successfully for commit `bc6ea758baa87f828a72b4df0176abc327dc261a`.
- Its job passed Gitleaks, Ruff, Mypy, pip-audit, PostgreSQL 16.16 connectivity, Alembic upgrades through `0003_multi_asset_market_data`, an ephemeral PostgreSQL custom-format dump/restore check, and the complete configured pytest command.
- The pip-audit log reported no known vulnerabilities. It skipped the local `amis (0.2.0)` project because it is not a PyPI package; this is not a vulnerability finding, but it means the local project itself is not independently audited by pip-audit.
- This CI environment is ephemeral. It does not prove a persistent production database, Supabase deployment, provider entitlement, broker connection, alert endpoint, or offsite backup.

## Confirmed implementation limitations from source inspection

1. The default execution runtime uses `UnavailablePortfolioStateProvider`; it intentionally rejects all orders until authoritative paper state and feed health are wired.
2. `ExecutionGateway` stores submitted intents/orders in process memory. Durable idempotency and crash-safe order recovery are not yet established.
3. `OperationsController` latches a reconciliation halt, but the inspected execution gateway does not consume that controller's halt state. Enforcement across the complete runtime path is therefore not yet demonstrated.
4. Reconciliation currently compares position quantities, order status/fill quantity, cash and equity; persistent ledger recovery and complete broker/account reconciliation remain outstanding.
5. Alert delivery has HTTPS webhook primitives and a two-sink satisfaction helper, but actual independent destinations and end-to-end acknowledgement are not configured or verified.
6. Provider adapters and ingestion are present, but provider entitlements, licensed historical coverage, independent source cross-checks and production feed operation are not evidenced.
7. The repository's documented candidate scores are heuristic ranks, not calibrated probabilities or evidence of profitability. No complete walk-forward/holdout certification evidence was found in the inspected repository tree.
8. README and older traceability documents contain stale descriptions of execution capability and database target. Documentation must be reconciled with the implemented branch and final deployment target.

## Execution controls

- Research, paper and live environments must remain separate.
- Strategies may not hold broker credentials or submit directly to adapters.
- Missing/stale portfolio state, feed health, risk inputs, reconciliation or critical operational dependencies must reject new risk.
- No live credentials are to be requested, stored or activated during this certification programme.
- Do not promote a gate based on a later gate's implementation. Dependencies may be built early, but each gate retains its own acceptance criteria.
- Record exact commit, workflow run, job logs, test results and limitations for every certification decision.

## Next work order

Complete the evidence inventory and remediation in dependency order: Gate 1, then Gate 2, Gate 3, Gate 4, Gate 5, and finally Gate 6 review. If an external dependency blocks verification, complete all independent work and record the exact blocker. Do not mark the gate PASS until the evidence exists.


## Gate 1 remediation record — active branch

The following remediation has been implemented on `engineering/risk-execution-combined`:

- Timeframe-aware latest-bar freshness checks now prevent stale observations from generating actionable discovery candidates. Historical bars remain ingestible for research. SQLite timestamps are explicitly interpreted as UTC on read because SQLite drops timezone metadata after the input boundary has normalized timestamps to UTC.
- Market observations now have database-level checks for positive prices, OHLC ordering, non-negative volume, quality-score bounds, futures contract metadata, and allowed adjustment semantics.
- The pre-existing market observation creation timestamp was renamed to the explicit `ingested_at` field, preserving existing timestamps rather than creating a redundant second clock.
- Equity/ETF observations carry `price_adjustment` provenance. Discovery fails closed unless the full feature window is explicitly split-adjusted or total-return-adjusted; unknown or raw adjustment semantics remain ingestible but cannot generate equity/ETF candidates.
- CSV, JSON REST, and provider-bar ingestion preserve adjustment metadata. Candidate evidence records the adjustment method.
- A deterministic additive futures back-adjustment engine and authenticated API endpoint were added. It isolates source and timeframe, requires contract symbols to match the requested root, checks venue/currency/multiplier consistency, and rejects rolls without same-timestamp overlap.

### New tests

- Latest stale 5-minute data cannot create a candidate even when the preceding history is fresh.
- Equity/ETF discovery rejects unknown corporate-action adjustment semantics.
- SQLite feature responses preserve UTC timestamp meaning.
- Database-level OHLC constraints reject invalid records that bypass Pydantic.
- Ingestion timestamps are populated.
- Futures roll adjustment is continuous at the roll point; missing overlap and malformed/duplicate bars fail closed.
- Futures splicing is exercised through the authenticated API.
- Alembic migration head now includes `0005_price_adjustment_provenance`.

### Gate 1 evidence still missing

- No actual historical market dataset is present in the repository tree. Therefore historical coverage, missing-bar rates, source cross-checks, and real-world data quality cannot yet be measured. A reproducible audit utility is now available at `scripts/audit_market_data.py`; it reports source/asset coverage, ingestion/observation ranges, quality flags, adjustment semantics, stale latest series, cross-source timestamp overlaps, and intraday gap candidates for calendar review. It has not yet been run against a real historical dataset.
- No provider credentials or confirmed data entitlements are configured in the repository. Provider adapter code does not prove licensed data access.
- No corporate-action event dataset is available to independently verify split/dividend adjustment factors.
- No exchange-specific futures roll calendar or actual contract overlap history has been audited. The current splicer is a deterministic, configurable calendar rule and must be validated against the selected market's contract specifications and source history.
- CI is not a substitute for a historical data audit or a persistent production database audit.

**Certification decision remains NOT CERTIFIED.** Gate 1 is under active remediation. Do not advance to Gate 2 until actual historical data and source provenance are available, the relevant audit is run, and the final CI run for the current branch head passes.


## Latest engineering verification

**Verified branch commit:** `5187d8b26c4874f76fe09860d6e62d81ddfbd206`  
**GitHub Actions run:** `50999715678` — SUCCESS  
**Run URL:** https://github.com/Tino137/AMIS2/actions/runs/50999715678

The successful run executed and passed the current code and audit-tool additions:

- Gitleaks secret scan
- Ruff
- Mypy
- pip-audit dependency security audit
- PostgreSQL 16.16 connectivity
- Alembic migrations through `0005_price_adjustment_provenance`
- PostgreSQL custom-format backup and restore check
- Complete automated test suite, including PostgreSQL integration and the new market-data audit tests

This verifies the current branch commit in an ephemeral CI environment. It does not certify historical dataset coverage, provider licensing or entitlements, production deployment, external broker connectivity, offsite backups, or live operations.

PR #10 remains open and unmerged into `main`. The branch implementation is tested; it is not yet merged or deployed. The data-audit utility is implemented and tested, but no real historical dataset has been audited.

**Gate 1 decision: NOT CERTIFIED.** Engineering remediation and its CI suite now pass. The remaining decisive blocker is real, licensed historical data plus independently verifiable source and corporate-action provenance, followed by a reproducible audit of actual imported coverage and quality.


### Reproducible data audit tooling

- `src/amis/data_audit.py` and `scripts/audit_market_data.py` now generate a JSON report from the configured database.
- The report separates confirmed database integrity checks from diagnostic gap candidates. It does not claim a missing bar without an expected session calendar and does not certify coverage without an expected instrument universe.
- `tests/test_data_audit.py` covers provenance counts, cross-source overlaps, stale latest series, and integrity summary output.
- The audit command is documented in the README. A real-data audit remains blocked until historical data is imported from a licensed source.
