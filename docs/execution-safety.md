# AMIS execution safety boundary

## Current release posture

AMIS remains research and paper-only. There is no live broker adapter in this release. The common BrokerAdapter is an interface, and PaperBroker is the only included implementation. Live mode is rejected at construction. Do not add live credentials or enable live trading as part of this work.

## Order path

Strategies create OrderIntent values and call ExecutionGateway.submit. They must not import or instantiate broker adapters. The gateway checks idempotency, queries the broker before retrying, obtains fresh governor approval, verifies decision, intent digest, portfolio version, timestamps, expiry, quantity and notional, and submits only after every check succeeds. Any governor exception or invalid approval rejects the order.

## Provider configuration

Provider keys are runtime-only environment secrets. Never commit .env, API keys, account identifiers or credentials. Twelve Data is normalized research OHLCV; FMP is an optional historical EOD cross-check. Confirm provider entitlements and exchange licensing before non-personal or redistribution use. Provider timestamps are normalized to UTC. Feed freshness and sequence validation must run before a bar can be consumed by a strategy.

## Reconciliation and alerts

Broker-reported orders, fills, positions and cash are the external-account source of truth. Reconciliation discrepancies must halt new risk and raise a critical alert. Unknown submission outcomes must be queried by the same client order ID; never submit a new ID to resolve uncertainty.

Configure two independent HTTPS webhook destinations using secret-manager values. A critical alert is not considered delivered unless at least two sinks acknowledge success.

## Secrets and recovery

Use GitHub Actions secrets for CI and the deployment platform's secret manager at runtime. Use least-privilege, read/trade-only credentials where supported; withdrawal permissions must never be granted to an automated trading process. Rotate and revoke credentials after suspected exposure.

Use encrypted PostgreSQL custom-format dumps, offsite retention, and restore into a clean isolated database. Verify migrations, row counts, constraints and application health after restore. Record RPO/RTO. A successful dump without a successful restore is not an accepted backup.

## Release gates

Live trading is prohibited until a production broker adapter exists; broker order/position/cash reconciliation is proven; all application entry paths are governor-gated; secret scanning is enforced; alert delivery is tested end-to-end; clean restore and rollback drills pass; and separate explicit approval authorizes any live mode.


## Pre-trade economics and feed-health requirements

An order intent must include a complete trade-economics record: win/loss probabilities, gross win/loss, spread, commission, slippage, funding, borrow and market-impact estimates. The execution governor independently computes net expected value and rejects missing, malformed or non-positive economics.

The portfolio snapshot must include a healthy market-data heartbeat and sequence status. Missing, stale, future-dated or unhealthy feed state blocks authorization. Daily-bar timestamps are not substitutes for a live provider heartbeat; the state provider must report receipt/heartbeat time separately.

The governor also requires an authoritative, fresh portfolio version. A caller cannot provide a trusted portfolio version through the public order API. Any changed portfolio state invalidates the earlier approval.
