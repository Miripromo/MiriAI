# MIRI Telegram phone alerts

This package contains the complete unified current-contract MIRI site plus optional server-side Telegram alerts. Your browser can be closed. The Render service, its collectors and Telegram must be available; delivery and phone notification timing are not guaranteed. Alerts are off until you connect your own private bot chat and explicitly enable them. No real messages were sent while building or testing this feature.

## Connect your phone

1. Install/open Telegram on your phone. Open the official [@BotFather](https://t.me/BotFather), send `/newbot`, and follow its instructions to create your personal MIRI bot. BotFather provides a bot token. Keep it private; do not paste it in this conversation, GitHub, browser URLs, screenshots or the public dashboard.
2. Open your newly created bot's chat on your phone and press **Start** (or send `/start`). Allow Telegram notifications in your phone's settings. Do not use a group/channel or someone else's chat. Use a dedicated bot that has no other webhook or bot program consuming its updates.
3. Review the GitHub change, then deploy this package to the **existing** Render service. Keep its `/data` disk and database. The Dockerfile includes the new `telegram_alerts.py` and `telegram_setup.py` files. This package replaces the earlier unified ZIP; no other ZIP is needed.
4. In that Render service's **Environment**, add `TELEGRAM_BOT_TOKEN` with your token as its private value. Leave alerts disabled for now. Save the environment change using Render's normal redeploy flow.
5. **On Render Free, Shell is unavailable.** On your Windows computer, extract this package and double-click `get_telegram_chat_id.cmd`. It uses the Python runtime already installed with Codex (or your installed Python launcher), and asks for your token with hidden input. Alternatively run `python telegram_setup.py` locally or in a supported Render Shell. Keep the helper open: it prints the verified bot username and a unique `/miri_setup_...` code. Send that exact code as a message in the private chat with that bot while the helper waits (up to 60 seconds). It prints your chat ID if the code arrives in exactly one private chat. It sends no messages, changes no webhook, acknowledges no update offsets and selects no recipient if the match is ambiguous. If it fails, the bracketed error code distinguishes token rejection, network errors, active webhook, competing polling, rate limits, old-update backlog and a missing setup message. No raw URL, token or private response is logged. Confirm the bot/chat is yours before continuing.
6. In Render's Environment, add `TELEGRAM_CHAT_ID` with that positive numeric private-chat ID, and `TELEGRAM_ALERTS_ENABLED` with the literal value `true`. Save/redeploy. Never put the token in render.yaml or the repository. The app reads credentials from the server environment only.
7. On MIRI, expand **Telegram phone alerts** under the current-call panel. It should say Telegram is configured. It will wait for a **new confirmed saved call**, not replay the current round's old calls. Check the next eligible call on your phone. Telegram acceptance in the dashboard is not proof your phone displayed it; check app permissions, notification settings and connectivity too.

Required environment variables:

| Name | Value |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | Your personal bot's secret token |
| `TELEGRAM_CHAT_ID` | Your own positive numeric private-chat ID |
| `TELEGRAM_ALERTS_ENABLED` | `true` to enable; absent/false disables sending |

If using the helper on your own computer instead, run `python telegram_setup.py` in the extracted package. It asks for the token with hidden input if the environment variable is absent. It does not save the token or send messages.

Render Free also spins down after 15 minutes without inbound traffic, pausing collectors and alerts. Its filesystem is ephemeral across restarts/redeploys/spin-down, so this SQLite design cannot preserve history or delivery deduplication reliably on that tier. The local helper solves the unavailable Shell step, but reliable unattended operation still requires always-running hosting and persistent storage. See [Render's Free service limitations](https://render.com/docs/free). The included blueprint targets a Starter service with a persistent disk; no paid change is made by preparing or running this helper.

## What triggers an alert

A background worker checks both BTC and ETH every five seconds, independent of which asset your dashboard displays. It only sends for a saved `miri-current-confluence-v1` UP/DOWN call that is no more than 60 seconds old and **still passes the current unified checks**. It rechecks conditions immediately before sending. Ticker, expiry, model and direction must match the active contract; spot, quote, candles and the server snapshot must still be fresh. WAIT, future/expired markets, the final 30-second cutoff, missing data, legacy calls, and stale/old calls do not send.

The message contains the asset, YES/UP or NO/DOWN, exact ticker, time remaining at send, confirmation/expiry/cutoff timestamps and a dashboard link. Times use America/Chicago when system timezone data is available; otherwise they are explicitly marked UTC. Time remaining is included either way. The link selects the asset but never forces a particular ticker/call into the dashboard. Reopen MIRI and verify that the **same ticker** still shows the same current call before deciding what to do; phone delivery can be delayed and conditions can change. An alert is not an order or a guaranteed win.

Only public signal/contract data is sent to your configured Telegram chat. No user trades, balances or P&L are inferred. The token and chat ID do not appear in the public API or alert text. There is no public subscription, chat-ID change, token entry or send-test endpoint, so other visitors cannot redirect alerts or trigger arbitrary messages through this feature.

## Duplicate and failure handling

SQLite persistently reserves a delivery for each ticker/model/recipient before network I/O. Successful sends, repeated polls, server restarts and WAIT → confirmed oscillation do not resend that call. Rotating a token for the same bot/chat preserves this deduplication; intentionally changing the recipient/bot can create a new destination-specific alert if the call is still new.

Telegram's sendMessage API has no application-supplied idempotency key. A timeout, server error or crash can leave delivery uncertain. Those attempts are not automatically retried, so the system may miss an alert rather than send duplicate trade prompts. A crash between reserving and sending can also miss an alert. Exactly-once phone delivery is not promised.

Only an explicit Telegram 429 rejection can be retried, respecting `retry_after`, with at most three attempts. Every retry must still satisfy freshness, call-age and cutoff checks. Rejected credentials/private-chat access are not repeatedly retried for the same call. Error logging uses sanitized status codes, never the token-bearing request URL. The dashboard reports off/incomplete/configured/last accepted/rejected/unconfirmed delivery status without revealing credentials or recipient IDs.

Preserve `/data` and use one service instance. Deleting the alert database table can erase deduplication; do not reset it to force a resend. This implementation starts its record with newly enabled calls; it does not send historical notifications. To mute it, set `TELEGRAM_ALERTS_ENABLED=false` in Render and redeploy. Trading criteria, saved predictions and settlements are unchanged by alert delivery success/failure.

## Review and tests

Run `python -m unittest -v`. Tests mock Telegram entirely: no real messages, accounts or credentials are used. They cover disabled settings, private-chat configuration, exact current-call matching, WAIT/stale/expired/future/cutoff suppression, old-call replay prevention, persistent deduplication, pre-send rechecks, uncertain-delivery handling, bounded rate-limit retries, secret redaction, sanitized public status, and read-only setup with ambiguous recipients.

No production deploy, Telegram setup or real delivery has been completed by preparing this package. Your own private bot configuration and a real next-call delivery check are still required.

Official references: [BotFather setup](https://core.telegram.org/bots/tutorial#obtain-your-bot-token), [Telegram Bot API](https://core.telegram.org/bots/api#sendmessage), [Render environment variables and secrets](https://render.com/docs/configure-environment-variables).
