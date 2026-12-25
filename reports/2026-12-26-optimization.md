# Miri AI Optimization Record — 2026-12-26

## Live endpoints checked
- `GET https://miri-ai.onrender.com/api/research` returned HTTP 200, but `report.models` was empty on repeated checks. Current official-settlement accuracy cannot be calculated for the active model or BTC/ETH.
- `GET https://miri-ai.onrender.com/api/state` returned HTTP 200. At the final read, active contracts were shown for BTC and ETH, but each had `current_call: null`, empty `calls`, empty `legacy_calls`, and empty `stats`. Signals were `WAIT`; model evidence did not create a verified outcome.
- The state feed cites Kalshi public API for contract metadata and explicitly says official settlement is CF Benchmarks RTI based; Coinbase spot/candles are proxy/technical context only. No settlement has been verified from the current snapshot.
- Production `/health`, logs and Render database were not accessed. Production persisted call/settlement records cannot be inspected via public endpoint, so historical accuracy/settlement evidence needs Render DB/log access or a populated read-only report endpoint.

## Code and CI
- Inspected GitHub `Miripromo/MiriAI` main at prior commit `df744d8867d001e7925179795295ee5c93cfe933` and tests workflow. CI runs Python unittest discovery and `node test_ledger.cjs`.
- Added branch `fix/research-nested-evidence-guards-20261226` and PR #30: https://github.com/Miripromo/MiriAI/pull/30
- Reporting-only change: normalize malformed nested evidence object types and non-list checks before report feature analysis; add a regression test. It does not modify signals, settlements, stored rows, database operations, deployment configuration, or production data.
- GitHub Actions: both observed `tests` checks completed successfully (run 51847848090, 51847885648).
- PR #30 merged by repository owner on 2026-12-25 21:07:13Z. New main commit: `f0ad965d257eea4f2ae4266c82c3453886f698f9`.
- Deployment was not triggered. Render config in main says `autoDeploy: false`; deployment mapping/identity and release safety were not verified. Do not deploy based on this record.

## Verified outcomes
- Current-run verified BTC: not available / unknown (no current report rows).
- Current-run verified ETH: not available / unknown (no current report rows).
- Current-run overall: not available / unknown (no current report rows).
- Do not interpret live quotes, spot/candle indicators, open contracts, or `WAIT` states as settled forecast outcomes.

## Blocker / next safe step
- Need authorized read-only access to Render database/logs, or an already-public endpoint that exposes a privacy-safe historical settled-call audit, to determine whether an empty report means no saved outcomes, a different active DB volume, failed persistence, or settlement backlog. Until then, no accuracy claim or model tuning is warranted.
- Continue read-only source review and isolated, tested reporting/UI improvements. Keep deployment disabled until service-to-repository mapping and release/rollback checks are verified.
