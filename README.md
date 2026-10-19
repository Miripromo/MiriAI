# MIRI AI — Kalshi public read-only integration

See [UPGRADE.md](UPGRADE.md) for the Miami dashboard refresh, momentum-v2 strength fix, settlement audit, browser-local manual trade ledger, tests, and reviewed GitHub/Render release procedure. No actual user trades are inferred or preloaded.

## What is included
- Coinbase Exchange BTC/ETH public spot samples (chart and simple momentum model).
- Kalshi public market discovery for `KXBTC15M` and `KXETH15M` (ticker returned by API, never guessed).
- Kalshi public YES/NO ask and bid quotes, as available in the market response.
- SQLite immutable first-write predictions keyed by official Kalshi ticker. Each is inserted only during its actual market interval and at least 30 seconds before close. If there is insufficient price history, it records no prediction.
- Official outcome verification only when Kalshi reports `status=settled` and `result=yes/no`. Closed or unavailable markets remain pending.
- Accuracy based on verified results only, not Coinbase spot proxies.
- Existing MIRI AI mobile-friendly interface with live contract information.

## Run locally
Requires Python 3.10+; no third-party packages.

```sh
python server.py
```

Open http://localhost:8000. Health: http://localhost:8000/health. API: http://localhost:8000/api/state.

## Deploy on Render
Create a private GitHub repository with these files at the repository root. In Render, choose New > Blueprint and select the repo. Review paid Starter service and persistent disk pricing before deploying. Render supplies a public onrender.com URL. The disk mounted at `/data` preserves SQLite across restarts. Use one instance only. For local persistent storage, leave DATA_DIR unset.

## Notes and limitations
- Public read-only endpoints require no trading API keys. No order placement exists.
- Quotes reflect the most recently polled public market response and are not executable guarantees; fees are excluded. Some markets/API revisions may omit ask fields; in that case the UI displays — rather than inventing a price.
- Market selection depends on open_time and close_time metadata. If no qualifying active market is returned, it shows unavailable rather than assuming a ticker.
- The first prediction for each active market is locked by INSERT OR IGNORE. There is no retroactive backfilling or relabeling of predictions.
- Settlement uses the official Kalshi YES/NO result, NOT Coinbase's spot price. Contract rules and any ties are determined by Kalshi.
- No predictions are made when the model is warming up or direction is WAIT. The strength number is not a probability.
- The SQLite + in-process collector design is a prototype. Production requires monitoring, backups, stronger ingestion guarantees, request retry/backoff, rate-limit handling, and one dedicated collector. Running multiple replicas would cause duplicate polling and lock contention.
- On network outages, data may be missing. The service never fabricates missing results.
- If Kalshi API changes field names or market lifecycle behavior, update the adapter after consulting the current official documentation.
