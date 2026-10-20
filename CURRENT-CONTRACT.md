# One current-contract call: Ichimoku-led v2

This is the unified replacement for the earlier separate momentum and Ichimoku panels. The old visual style, palm logo, BTC/ETH selection, chart windows, official quotes/rules, saved history and CSV export remain. The main panel now displays one UP / DOWN / WAIT, tied to an exact official ticker and expiry. No momentum-only or parallel shadow call is issued.

Model: `miri-current-confluence-v2`. This is a deterministic rule set, not a trained AI model or a calibrated win probability. Its future win rate is unknown. The filters below are conservative research choices; they have not been optimized or backtested for a profitability claim. Fewer signals do not automatically mean better returns.

Optional server-side Telegram phone alerts use this same current-call decision and do not change the model. See [PHONE-ALERTS.md](PHONE-ALERTS.md) for private setup, freshness/deduplication rules and delivery limitations.

## What changed in v2

The momentum/Ichimoku agreement veto is removed. A confirmed Ichimoku direction can now pass when short-term momentum is weak, warming up or pointing the other way. The separate **Live price still aligned** guard remains: spot must still be beyond cloud/Kijun in the called direction. This is a smaller relaxation than removing both filters. It may admit additional setups, including counter-momentum ones; a higher win rate or better return is not established.

All current-contract, candle-completion, freshness, target, quote, cutoff, immutable-call and phone-alert safeguards remain. The model version is new so v1 outcomes do not inflate v2 statistics. Existing saved calls are never rewritten. If the current ticker already has a v1 saved call, it is preserved and the v2 display waits for the next contract instead of issuing a replacement call or duplicate alert.

## All required checks

1. The API returns the selected asset's official active/open binary market, with a known opening time, a current interval no longer than 15 minutes, no result or provisional flag, and supported greater/greater-or-equal rules. Future/prelisted, expired, paused, wrong-series and unsupported markets abstain. No ticker is guessed from a clock.
2. The successful Kalshi lookup is fresh (45 seconds by default).
3. At least 30 seconds remain before close. At the cutoff the live display returns to WAIT, even if a call was saved earlier.
4. Coinbase spot is valid and fresh (45 seconds by default), without a feed error.
5. Ichimoku has 78 consecutive completed one-minute OHLC candles, no gaps or invalid/conflicting data, no candle feed error, and the latest candle ended within 150 seconds. Unfinished/future candles never enter calculations; a two-second publication guard applies. Missing bars are not fabricated.
6. At least the two latest completed one-minute candles are inside this contract's own interval. Older bars are allowed only as indicator history. There is no call based exclusively on pre-open candles.
7. Full Ichimoku confirmation determines the direction; momentum agreement is no longer required. UP requires the completed close above cloud/Kijun, Tenkan above Kijun, bullish current and projected clouds, and Chikou clearing the high of the candle 26 bars back. DOWN mirrors all conditions. Flat, mixed or inside-cloud Ichimoku conditions abstain. Momentum remains in diagnostics and frozen evidence but neither its direction, warm-up nor strength vetoes a call. Its clipped numerical strength is not displayed as confidence.
8. Current spot still sits beyond the cloud and Kijun in that direction; a completed bullish candle cannot authorize a call after live spot has already fallen back through those levels.
9. Both current Coinbase spot and the completed close are on the called side of the published official target. Missing/non-numeric targets abstain. This is a **proxy alignment check**: Coinbase is not Kalshi's CF Benchmarks settlement index. The proxy can disagree with the official outcome.
10. The called side has a valid reference ask strictly between 0 and 100 cents. This only checks quote availability, not execution, fair value, expected return or profitability. Fees and slippage are not modeled.

Ichimoku settings are 9/26/52 with explicit 26-bar displacement. The current cloud uses Span A/B computed 26 bars earlier, while projected Span A/B use the current calculations. Chikou compares the completed close with a known historical candle range. A fresh Tenkan/Kijun crossover is calculated but not required for an established trend. No future prices are read.

## One call per exact contract

The collector records the first passing combined call once in `contract_calls`, including ticker, creation/cutoff/close times, model, reference price and frozen market/momentum/Ichimoku/check evidence. Calls never flip or overwrite after recording. If checks fail later, or a passing opposite direction conflicts with that saved call, the current display returns to WAIT. History retains the saved forecast for honest outcome scoring.

The current display requires a saved call from this model for the exact active ticker and expiry. It clears on expiry, cutoff, a future round, a ticker mismatch, stale feeds or lost connection. It does not carry an old call into the next round or promote a legacy momentum call. If checks pass before the collector has saved the new call, the display waits for that save. Each new contract starts its own checks.

Saved calls and actual trades are different. No orders are placed, no trades are inferred, and no user P&L is invented. UP maps to YES and DOWN to NO only for the supported greater/greater-or-equal contracts. Always read the official market rules.

## Track record and migration

The unified track record starts from this model's own new calls. Only matching-ticker, finalized/settled, nonprovisional official YES/NO results verify them. New calls retain settlement source evidence. A closed but unfinalized market remains pending; a failed lookup does not invent an outcome. Historical models appear labeled in the single call-history table but do not inflate the unified model's accuracy. A small sample or high historical accuracy does not prove a profitable edge after entry price and fees.

`init()` adds the `contract_calls` table. Existing samples, legacy predictions and old shadow-assessment records remain intact. New momentum-only predictions and shadow assessments are no longer created. Historical calls are not backfilled or relabeled. The API's `signal` is now the unified decision; `momentum` and `ichimoku` are supporting diagnostics, not separate recommendations. `current_call` is the matching saved unified forecast. `calls` and `stats` refer to unified records, and `legacy_calls` preserves access to older history.

## Run, test and release

Python 3.10+, standard library only:

```
python -m unittest -v
python server.py
```

Open http://localhost:8000. Both spot and candle history must be ready; fetching sufficient completed OHLC history can avoid a 78-minute startup wait. Each active round still needs two completed candles of its own.

The tests cover independent formula references, displacement, no lookahead, bar completion and gaps, UP/DOWN/WAIT, current-round timing, future/expired/paused/wrong-asset markets, target/quote/cloud conflicts, stale data, immutable unified records, legacy bypass prevention, rollover and official settlement. Desktop/mobile browser checks cover the single call, asset switching, exact ticker/model/expiry binding, disconnection, feed errors and the cutoff clearing without another poll. These are implementation checks, not a performance backtest.

Review the updated PR before deploying. The full ZIP contains the complete original-style site with the unified model; it replaces the earlier separate-panel package. Keep `server.py`, `ichimoku.py`, `telegram_alerts.py`, `telegram_setup.py`, `dashboard.js`, `index.html` and `Dockerfile` together at the repository root. Docker copies all required files. Back up SQLite consistently, retain Render's existing `/data` disk, `DATA_DIR=/data`, one instance and `/health` check. Do not replace the service or reset its database. Verify the existing Render service's Auto-Deploy setting separately; this package leaves the blueprint's auto-deploy disabled.

After review/merge, use Render's Manual Deploy → Deploy latest commit. Confirm `/api/state` reports `model_version=miri-current-confluence-v2`, one unified `signal`, exact `current_call` binding, WAIT when any check fails, and no new momentum-only records. Observe a new passing contract through official settlement. No production deployment is performed while preparing the PR or ZIP.

For rollback, redeploy the original version and retain the disk. The old server ignores `contract_calls`, so the new model's records remain on disk without being relabeled as original predictions.

Sources: [Ichimoku calculations](https://www.tradingview.com/support/solutions/43000589152-ichimoku-cloud/), [Coinbase candles](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles), [Kalshi market metadata and settlement fields](https://docs.kalshi.com/api-reference/market/get-market).
