# Miri AI Optimization Cycle Report — 2026-12-09

## Evidence collected
Production endpoints `https://miri-ai.onrender.com/api/research` and `/api/state` responded HTTP 200. Current research report generated at epoch 1796763707:
- `miri-current-confluence-v1`: 329 recorded, all 329 verified, 229 wins, 100 losses, 0 pending, 69.6%. Arithmetic reconciles: 229/329 = 69.6049%.
- BTC 112/162 (69.1%); ETH 117/167 (70.1%).
- The 57.1% value is the `momentum_strength=high` cohort (24 wins of 42 verified), not overall accuracy; `very_high` cohort is 78/103 (75.7%). These are descriptive cohorts, not proof of predictive value.
- UI currently labels sample `329 / 30 verified outcomes`; 30 is the minimum interpretation threshold, not sample size. This label is misleading.
- Live API showed WAIT calls; missing current-round candles/momentum agreement for BTC and additionally price/target alignment for ETH. This is expected abstention when checks fail.

## Architecture checked
`server.py` runs a Python standard-library threaded server, SQLite storage, Coinbase spot/candles + Kalshi public read-only market/settlement collection. `contract_calls` holds ticker-keyed immutable first-write records and frozen evidence; `research_report.py` summarizes official finalized Kalshi outcomes. `ichimoku.py` makes a deterministic UP/DOWN/WAIT decision. `CURRENT-CONTRACT.md` states future performance is unknown and no parallel shadow call is currently issued. `render.yaml` specifies Docker service `miri-ai-kalshi`, `/health`, `/data` disk, auto-deploy disabled.

## Historical variance conclusion
Current snapshot verifies correct current arithmetic but cannot reconstruct how the display moved from 57% to 70%. The endpoint gives latest aggregates/cohorts, not dated historical snapshots. Potential explanations (new outcomes, asset/model denominator changes, legacy/unified scopes or cohort substitution) remain hypotheses. Must inspect backed-up immutable records and dated historical reports to establish cause.

## Operations and safety
Two routines are scheduled and armed in StarNet (nightly repo/live review at 02:00 Asia/Dubai; read-only freshness checks every 6h). These are not guaranteed if the station scheduler/device is off and do not run continuous code, merge or deploy by themselves.

A branch `miri/label-sample-threshold-clarification` and open PR #22 were created. During an access failure, that branch received placeholder index.html commits and an approximate restoration; its file is not byte-verified. PR #22 explicitly says DO NOT MERGE/DEPLOY. Production was not changed. Close the PR and delete/reset this branch before any further work. No prediction-engine changes, shadow system, GUI patch, test run or deployment completed.

## Next steps
1. Close PR #22 and delete/reset its branch; fetch exact upstream checkout and verify files before editing.
2. Run `python -m unittest -v` and project build/browser tests from local checkout.
3. Obtain consistent read-only SQLite backup; independently compare stored prediction records against official Kalshi ticker settlements; calculate cumulative accuracy by timestamp, asset, model version and cohort to explain fluctuation.
4. Implement shadow testing only after specifying immutable experimental predictions and walk-forward evaluation; keep out of production signal/display until evidence supports it.
5. Correct the diagnostic label via an exact minimal source edit and DOM test.
6. Confirm Render service-to-repository/commit linkage and rollback/disk backup before manual deploy; auto-deploy is disabled in blueprint.
