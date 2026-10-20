# Ichimoku alongside the original MIRI analysis

This package builds on the restored original dashboard and momentum-v1, not the reverted Miami/model-v2 upgrade. The original strength calculation, saved calls, track record, settlement path, charts and palm logo remain. There is no manual trade ledger in this version. Nothing places orders or claims that any user executed a trade.

## What is added

An independent Coinbase candle worker requests up to 180 one-minute OHLC candles per asset using an explicit UTC time range, once per minute near the bar close. It is separate from the original spot collector, so candle HTTP failures do not block original momentum calls. The default no-range Coinbase endpoint returned stale ETH history during verification; the explicit-range endpoint used here returned current BTC and ETH candles. Freshness is still checked on every calculation and displayed to the user.

Only fully completed candles are eligible, with a two-second publication guard. Unfinished and future bars are ignored. Finite values, OHLC bounds, timestamps and duplicate consistency are checked. The latest 78 bars must be consecutive. Missing bars are never filled; inadequate, stale, invalid or failed candle data produces WAIT for this additional analysis. The freshness limit is 150 seconds after the latest completed bar end.

Calculations use the standard 9/26/52 lengths and explicit 26-bar displacement:

- Tenkan: midpoint of highest high and lowest low over 9 completed bars.
- Kijun: the same midpoint over 26 completed bars.
- Current cloud Span A: average of Tenkan/Kijun **calculated 26 bars ago**.
- Current cloud Span B: 52-bar midpoint **calculated 26 bars ago**.
- Projected cloud: today's Span A/B calculations, plotted 26 bars ahead, kept separate from the current cloud.
- Chikou: latest completed close plotted 26 bars back, compared with that historical candle's entire high/low range. This is a conservative confirmation rule. No future close is read.
- Tenkan/Kijun crossover: last completed bar's crossing versus its previous bar. Alignment is distinct from a fresh crossover.

UP requires the close above the current cloud and Kijun, bullish Tenkan/Kijun alignment, bullish current and projected cloud ordering, and bullish Chikou clearance. DOWN mirrors all conditions. Flat, inside-cloud or mixed conditions give WAIT. A fresh crossover is displayed but not required for an established trend. These strict confirmation rules are an explicit research choice, not a universal Ichimoku trading system or settings optimized for 15-minute prediction contracts.

The live combined reading is directional only when this full Ichimoku confirmation agrees with fresh original momentum. It has no invented probability or extra numerical confidence boost. Completed-candle context can differ from the live spot quote because it updates once per minute.

## Prospective evaluation

The original calls continue to use momentum-v1. This release does **not** switch their model or require Ichimoku approval. The new panel is experimental analysis alongside those calls.

For every newly inserted original call, `ichimoku_assessments` freezes the current Ichimoku evidence, direction or WAIT, reason, original momentum and timestamp. Outages and warm-up are saved as WAIT instead of silently omitted. The assessment is immutable and shares the original call's recording time. A failed optional record leaves the original call intact; it is logged and not retroactively filled. Existing historical calls are never recreated. If a contract already has a saved call from before installation, assessment recording starts with a subsequent new eligible contract.

Assessment results join the original prediction's official Kalshi outcome, so closed but unfinalized markets remain unscored. The panel shows coverage/abstentions, finalized confirmation accuracy, and original accuracy on the recorded cohort. The confirmation subset differs from the original cohort, so accuracy comparisons alone do not prove an edge. There are no entry prices, fees, slippage or realized P&L; neither indicator agreement nor historical direction accuracy establishes profitability.

## Run and verify

Python 3.10+; standard library only:

```
python -m unittest -v
python server.py
```

Open http://localhost:8000. The new context appears below the existing chart/momentum section. It may preload enough real candle history at startup, so there is no need to wait 78 minutes if the API returns sufficient consecutive history. Spot momentum still needs its usual 12 fresh samples. A candle gap or outage pauses only the extra analysis.

Validation completed: 16 calculation/integration tests cover exact midpoint values, 26-bar alignment, independent randomized reference calculations, crossover versus alignment, Chikou range clearance, lookahead exclusion, bar completion, duplicates, gaps, invalid data, outages, stale data, original call preservation, immutable assessment records, no historical backfill and official-result scoring. Desktop/phone browser tests cover agreement, disagreement, stale/error/disconnected states, unchanged original readings, safe evidence rendering and page overflow. Both live public BTC and ETH candle feeds were parsed using the collector's explicit time ranges. These are implementation checks, not a performance backtest.

## GitHub / Render

Review the Ichimoku PR against the restored original on main. The full ZIP is self-contained and already contains the restored original baseline plus Ichimoku; no previous ZIP is required. Unused ledger files and v2 tests left behind by the manual rollback upload are removed, since that functionality was reverted.

Keep `server.py`, `ichimoku.py`, `index.html` and `Dockerfile` together at the repository root. The Dockerfile copies the new module. Keep Render's existing `/data` disk, `DATA_DIR=/data`, one service instance and `/health` check. Do not replace the service or delete its disk. Review changes before manually deploying; no production deployment is performed by this package. Auto-deploy remains disabled in render.yaml, but verify the existing service settings separately.

After review, use the existing Render service's Manual Deploy → Deploy latest commit. Confirm `/api/state` has `symbols.BTC.ichimoku`, `confluence` and `ichimoku_comparison`, while original predictions remain labeled `momentum-v1`. Verify both assets, candle timestamps, WAIT on failures and the first new frozen assessment. Back up the SQLite database consistently before release. Migration adds only one table and leaves existing rows intact.

To remove this extra analysis, redeploy the original rollback version. It ignores the extra assessment table; keep the disk intact. No production changes have been made as part of preparing this feature.

Sources: [TradingView's Ichimoku calculation and interpretation](https://www.tradingview.com/support/solutions/43000589152-ichimoku-cloud/), [Coinbase Exchange candle schema and limits](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles).
