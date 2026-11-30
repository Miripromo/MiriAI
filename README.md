# MIRI AI — Kalshi public read-only integration

Momentum and Ichimoku now drive one current-contract UP/DOWN/WAIT call. See [CURRENT-CONTRACT.md](CURRENT-CONTRACT.md) for the unified model, data/timing checks, historical-record preservation, tests, limitations and release instructions. The new model has no established win rate.

Optional Telegram phone alerts run on the server even with your browser closed. They are disabled until your private bot is configured. See [PHONE-ALERTS.md](PHONE-ALERTS.md) for setup and delivery limitations; keep tokens out of chat and GitHub.

## What is included
- Coinbase Exchange BTC/ETH public spot samples (chart and simple momentum model).
- Kalshi public market discovery for `KXBTC15M` and `KXETH15M` (ticker returned by API, never guessed).
- Kalshi public YES/NO ask and bid quotes, as available in the market response.
- SQLite immutable first-write combined calls keyed by official Kalshi ticker. Each is inserted only after all unified checks pass during its actual market interval, after two current-round completed candles and at least 30 seconds before close. Missing history or disagreement yields WAIT.
- Official outcome verification only for the matching ticker when Kalshi reports finalized/settled, nonprovisional `result=yes/no`. Closed or unavailable markets remain pending.
- Accuracy based on verified results only, not Coinbase spot proxies.
- Existing MIRI AI mobile-friendly interface with live contract information.

## Run locally
Requires Python 3.10+; no third-party packages.

```sh
python server.py
```

Open http://localhost:8000. Health: http://localhost:8000/health. API: http://localhost:8000/api/state.

## Deploy on Render
Review the PR, back up SQLite consistently, then update the existing Render service using Manual Deploy after merging the reviewed changes. Keep the existing `/data` disk and `DATA_DIR=/data`; do not replace the service or reset its disk. Use one instance only. See CURRENT-CONTRACT.md for verification and rollback. For local storage, leave DATA_DIR unset.

## Notes and limitations
- Public read-only endpoints require no trading API keys. No order placement exists.
- Quotes reflect the most recently polled public market response and are not executable guarantees; fees are excluded. Some markets/API revisions may omit ask fields; in that case the UI displays — rather than inventing a price.
- Market selection depends on open_time and close_time metadata. If no qualifying active market is returned, it shows unavailable rather than assuming a ticker.
- The first combined call for each active market is locked by INSERT OR IGNORE in contract_calls. There is no retroactive backfilling or relabeling of predictions.
- Settlement uses the official Kalshi YES/NO result, NOT Coinbase's spot price. Contract rules and any ties are determined by Kalshi.
- No predictions are made when any unified check fails or direction is WAIT. The checks-passed count is not a win probability.
- The SQLite + in-process collector design is a prototype. Production requires monitoring, backups, stronger ingestion guarantees, request retry/backoff, rate-limit handling, and one dedicated collector. Running multiple replicas would cause duplicate polling and lock contention.
- On network outages, data may be missing. The service never fabricates missing results.
- If Kalshi API changes field names or market lifecycle behavior, update the adapter after consulting the current official documentation.

## Research diagnostics update
The current unified signal logic is unchanged. Completed Ichimoku analysis now also records EMA 9/21 alignment, RSI(14), ATR(14), ATR as a percentage of close, and an RSI zone in each saved call's frozen evidence. These are **research-only diagnostics** (`use_for_live_signal=false`): they do not create extra signals, filter existing calls, or represent probabilities. Use verified settled calls and a chronological walk-forward evaluation before considering any feature for live gating. The test suite covers the current unified server, indicator calculations, and Telegram alert safeguards.
