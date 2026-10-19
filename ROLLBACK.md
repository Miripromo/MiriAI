# Restore the original MIRI version

Restores server.py, index.html, Dockerfile, and README.md from commit 28ba907 (the version before the dashboard/model/ledger upgrade). Removes upgrade-only scripts and tests. Keeps Render auto-deploy disabled to preserve manual release review. Existing unrelated download files are untouched.

This restores momentum-v1 and the old dashboard. It does not establish that the old model is profitable. The original 100/100 clipping behavior returns with the original formula; strength remains distinct from win probability.

No database records are deleted or relabeled. The original server can read the existing predictions table, including momentum-v2 rows, and ignores the additional settlement_audit table. Existing v2 saved calls remain immutable: a current contract with an already-saved v2 call will not receive a replacement v1 call. New eligible contracts use v1. The old dashboard's summary displays v1 results.

The manual ledger UI is removed; existing browser localStorage records remain on the same origin. Download a ledger backup from the upgraded page before deployment if you need those records accessible independently.

After review/merge, use the existing Render service's Manual Deploy → Deploy latest commit. Preserve its /data disk, DATA_DIR=/data, and one instance. Alternatively deploy the known-good commit 28ba907 directly through Render's Manual Deploy → Deploy a specific commit. Do not reset or replace the disk. Verify /api/state no longer reports a top-level momentum-v2 model_version, the original dashboard returns, and new eligible calls use momentum-v1. Historical v2 rows can still appear in the API; their presence alone does not mean v2 is still running.

The rollback PR does not deploy or merge itself.
