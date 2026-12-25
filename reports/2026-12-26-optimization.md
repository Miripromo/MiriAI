# Miri AI Optimization Record — 2026-12-26

## Live endpoints checked
- `GET https://miri-ai.onrender.com/health` returned HTTP 200, `ok: true`, and a reported uptime of 72 seconds on this run. This confirms endpoint health only; it does not establish that this Render service is mapped to this repository/main commit.
- `GET https://miri-ai.onrender.com/api/research` returned HTTP 200 and one record for `miri-current-confluence-v1`: one BTC call, pending; zero verified. ETH had zero calls. Accuracy is undefined for BTC, ETH, and overall.
- `GET https://miri-ai.onrender.com/api/state` returned HTTP 200. BTC had one current pending UP call for `KXBTC15M-26DEC251630-30`, not settled. ETH had no saved call and displayed WAIT. No verified outcome in the snapshot.
- Kalshi contract metadata/rules state that official result uses CF Benchmarks RTI. Coinbase spot/candles in the snapshot are proxy/technical context, not official settlement evidence. Live values, a UP state, or a WAIT state are not settlement accuracy.
- The historical call / settlement sample is too small (one pending BTC record, zero verified) for any accuracy claim or tuning.
- Render logs and database were not accessed. Public endpoints do not explain the prior empty report or provide a useful settled history sample.

## Code, CI, and deployment
- Current GitHub main before this run: `f27de204b89824a9805fc78196b64e64f769c372`.
- Added PR #32: https://github.com/Miripromo/MiriAI/pull/32, isolated branch `research/official-settlement-chronology-2026-12-26`.
- Reporting-only change adds chronology of DB-verified calls using saved `settlement_evidence`, sorted by official `settlement_ts` with fallback ordering for flagged records. It verifies matching ticker, finalized/settled status, non-provisional flag, and result parity; unverified/missing/malformed evidence is flagged and never asserted official. BTC/ETH counts of evidence-verified records are included. No live lookup, signal logic, DB writes/schema changes, production data changes, or trading.
- PR CI run `51850171766` initially failed due to test fixture ticker/order assertions; corrected the tests. CI run `51850171766` final check passed at 2026-12-25 21:25:00Z. Main’s merged commit is `3ba66e527f5fd59a8da17c17f1410377056fceca` (PR merge confirmed 21:25:21Z).
- No deployment was triggered. `render.yaml` declares `autoDeploy: false`; deployed service identity/repository mapping and release/rollback readiness remain unverified.

## Verified outcomes at final live API check
- BTC: 1 call, 0 officially verified, 1 pending; accuracy not available.
- ETH: 0 calls, 0 officially verified; accuracy not available.
- Overall: 1 call, 0 officially verified; accuracy not available.

## Blocker / next safe step
- Need authorized read-only Render database/log access, or populated privacy-safe historical output, to diagnose persistence/history and evaluate chronological finalized outcomes. Do not tune based on this sample.
- Continue reviewable test-backed, reporting-only changes. Do not deploy until deployment identity and release safety are verified.
