# MIRI dashboard, audit, and manual ledger upgrade

## What changes

The existing palm icon, BTC/ETH selectors, live chart windows, public quotes, market rules, immutable saved calls, CSV export, and SQLite storage remain. The dashboard adds a restrained Miami palette, responsive forms, feed lookup times/errors, settlement audit evidence, and a separate manual ledger.

The 100/100 issue is reproducible in momentum-v1: it divides five-return momentum by single-return volatility and clips at 100. Momentum-v2 scales volatility by sqrt(5) and maps normalized magnitude through `100 * (1 - exp(-magnitude / 2))`, limited to 99.9 after rounding. This is a heuristic strength scale, not a calibrated probability or evidence of improved forecasting. Twelve fresh samples and the existing abstention threshold still apply. Historical v1 records are preserved and model-specific track records remain selectable. New directional calls require a greater/greater-or-equal contract; unsupported payoff definitions abstain.

Settlement retains official ticker, status, result, provisional flag, settlement timestamp/value, and rules from the latest lookup, plus attempt count, lookup time, and error. Only a matching, finalized/settled, nonprovisional YES/NO response verifies a call. Pending lookups rotate by oldest check so an unresolved backlog cannot starve newer contracts. This stores the latest evidence, not an immutable history of every HTTP response. Historical verified calls without source evidence are explicitly labeled legacy; they are not silently reverified or rewritten.

The manual ledger starts empty. It neither imports predictions as trades nor infers that the owner placed any orders. YES and NO refer to the purchased side; both use `quantity × (exit cents − entry cents) / 100 − total dollar fees`. Open rows have no realized P&L. Whole-position rows can be edited/closed; split partial exits into separate quantity rows and allocate fees. Analytics cover net realized P&L, closed/open counts, win rate, ROI, profit factor, and exit-ordered maximum drawdown. Values are rounded to cents per row.

Ledger records live only in this browser's localStorage under `miri.manual-ledger.v1`. They are not uploaded to the public server and do not sync between devices. Download JSON backups regularly. Import validates the backup and restores only into an empty ledger. There is no account connection or order placement. A device/browser change or cleared browser data requires restoring a backup. All same-origin scripts can access localStorage, so do not add untrusted scripts to this site.

## Validate locally

Python 3.10+ and Node.js 18+:

```
python -m unittest -v
node test_ledger.cjs
python server.py
```

Open http://localhost:8000. `/api/state` adds `model_version`, feed attempt/success times, and audit fields without removing the existing fields. `/health` remains process liveness; consult feed cards and `/api/state` for upstream readiness. Only the page, ledger script, and named API paths are served; SQLite and source files are not exposed.

## Review and deploy on GitHub / Render

1. Review the upgrade pull request against `main`. Run the tests and inspect both desktop and mobile layouts, an outage state, empty records, and manually entered test trades on a staging browser. Test entries are not real user trades.
2. Before merging, set the existing Render service's **Settings → Auto-Deploy → Off** if a manual production release is desired. A merge into a connected branch can otherwise deploy automatically. The blueprint includes `autoDeploy: false`, but changing this file does not guarantee the existing service settings have been synchronized.
3. Back up the existing persistent SQLite database consistently with SQLite's backup facility (not a live copy of only `miri.db` while WAL writes are active). Preserve `/data`, `DATA_DIR=/data`, and one service instance. The migration only adds the audit table; it does not delete samples or predictions. A persistent disk deployment may have downtime.
4. After review and merge, open the existing Render service's **Manual Deploy → Deploy latest commit**, or deploy the reviewed commit explicitly. Keep Docker runtime, existing persistent disk, and `/health` health check. Do not create a replacement service if retaining the existing URL/data is important.
5. Verify `/health`, `/api/state` with `model_version=momentum-v2`, both collectors, rule/quote display, existing v1 history, and the first new eligible call. Allow at least 12 fresh samples after a gap. Observe a contract through official final settlement and inspect its source evidence. New-model accuracy remains unavailable until verified outcomes exist.
6. To roll back, use Render's previous known-good deploy/commit. Leave the disk in place. The old server ignores the additional audit table; v2 prediction rows remain labeled v2. Download browser ledger backups before changing hostname/origin, since localStorage is origin-specific.

No production deployment or merge is part of this change. No secrets or private trade records belong in GitHub.

Official references: [Kalshi Get Market](https://docs.kalshi.com/api-reference/market/get-market), [Render deploy controls](https://render.com/docs/deploys), [Render blueprint specification](https://render.com/docs/blueprint-spec).
