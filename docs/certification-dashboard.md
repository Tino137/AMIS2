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
