
"""
Miri AI — 15-minute contract confluence model
Version: miri-15m-confluence-v3

Uses completed Coinbase 1-minute candles for short-term trend analysis.
Signals are research outputs, not calibrated probabilities or guarantees.
"""

import math
import time


MODEL = "miri-15m-confluence-v3"
TIMEFRAME_SECONDS = 60
MIN_BARS = 30
MAX_AGE = 150

EMA_FAST = 5
EMA_SLOW = 13
RSI_PERIOD = 7
ATR_PERIOD = 14


def _number(value, default=None):
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError):
        return default


def _timestamp(value):
    result = _number(value)
    if result is None:
        return None
    if result > 10_000_000_000:
        result /= 1000
    return int(result)


def candles_from_response(raw, now=None):
    """Normalize Coinbase candle responses into completed 1-minute bars."""
    now = int(now or time.time())

    if isinstance(raw, dict):
        raw = raw.get("candles", raw.get("data", raw.get("results", [])))

    if not isinstance(raw, list):
        return []

    output = []

    for item in raw:
        try:
            if isinstance(item, dict):
                stamp = _timestamp(
                    item.get("start", item.get("time", item.get("timestamp")))
                )
                low = _number(item.get("low"))
                high = _number(item.get("high"))
                open_price = _number(item.get("open"))
                close = _number(item.get("close"))
                volume = _number(item.get("volume"), 0.0)

            elif isinstance(item, (list, tuple)) and len(item) >= 6:
                # Coinbase Exchange format:
                # [time, low, high, open, close, volume]
                stamp = _timestamp(item[0])
                low = _number(item[1])
                high = _number(item[2])
                open_price = _number(item[3])
                close = _number(item[4])
                volume = _number(item[5], 0.0)
            else:
                continue

            if stamp is None:
                continue

            # Never use a candle that has not fully closed.
            if stamp + TIMEFRAME_SECONDS > now:
                continue

            if None in (low, high, open_price, close):
                continue

            if min(low, high, open_price, close) <= 0:
                continue

            output.append({
                "time": stamp,
                "low": low,
                "high": high,
                "open": open_price,
                "close": close,
                "volume": volume or 0.0,
            })

        except (TypeError, ValueError, OverflowError):
            continue

    output.sort(key=lambda candle: candle["time"])

    # Remove duplicate timestamps.
    unique = {}
    for candle in output:
        unique[candle["time"]] = candle

    return list(unique.values())


def ema(values, period):
    if not values or period <= 0:
        return None

    values = [_number(value) for value in values]
    if any(value is None for value in values):
        return None

    multiplier = 2.0 / (period + 1.0)
    result = values[0]

    for value in values[1:]:
        result = (value * multiplier) + (result * (1.0 - multiplier))

    return result


def _rsi(values, period=RSI_PERIOD):
    if len(values) <= period:
        return None

    changes = [
        values[index] - values[index - 1]
        for index in range(len(values) - period, len(values))
    ]

    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]

    average_gain = sum(gains) / period
    average_loss = sum(losses) / period

    if average_loss == 0:
        return 100.0 if average_gain > 0 else 50.0

    relative_strength = average_gain / average_loss
    return 100.0 - (100.0 / (1.0 + relative_strength))


def _atr(candles, period=ATR_PERIOD):
    if len(candles) <= period:
        return None

    ranges = []

    for index in range(1, len(candles)):
        current = candles[index]
        previous_close = candles[index - 1]["close"]

        true_range = max(
            current["high"] - current["low"],
            abs(current["high"] - previous_close),
            abs(current["low"] - previous_close),
        )
        ranges.append(true_range)

    if len(ranges) < period:
        return None

    return sum(ranges[-period:]) / period


def _roc(values, periods):
    if len(values) <= periods or values[-periods - 1] == 0:
        return None

    return (
        (values[-1] / values[-periods - 1]) - 1.0
    ) * 100.0


def _macd(values):
    if len(values) < 30:
        return None, None, None

    macd_values = []

    for index in range(13, len(values)):
        history = values[:index + 1]
        fast = ema(history[-20:], 5)
        slow = ema(history[-30:], 13)

        if fast is not None and slow is not None:
            macd_values.append(fast - slow)

    if not macd_values:
        return None, None, None

    line = macd_values[-1]
    signal = ema(macd_values, 4)

    if signal is None:
        return line, None, None

    return line, signal, line - signal


def analyze(candles, now=None):
    """Analyze completed candles and return dashboard-compatible fields."""
    now = int(now or time.time())

    if not isinstance(candles, list):
        candles = []

    candles = sorted(
        candles,
        key=lambda candle: candle.get("time", 0)
    )

    if len(candles) < MIN_BARS:
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": "Waiting for completed candle history",
            "timeframe_seconds": TIMEFRAME_SECONDS,
            "settings": [EMA_FAST, EMA_SLOW, RSI_PERIOD, ATR_PERIOD],
            "bars": len(candles),
            "model_version": MODEL,
            "source": "Coinbase Exchange completed 1m candles",
        }

    latest = candles[-1]
    bar_end = int(latest["time"]) + TIMEFRAME_SECONDS

    if now - bar_end > MAX_AGE:
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": "Completed candle data is stale",
            "timeframe_seconds": TIMEFRAME_SECONDS,
            "settings": [EMA_FAST, EMA_SLOW, RSI_PERIOD, ATR_PERIOD],
            "bars": len(candles),
            "bar_end": bar_end,
            "model_version": MODEL,
            "source": "Coinbase Exchange completed 1m candles",
        }

    closes = [candle["close"] for candle in candles]

    ema_fast = ema(closes[-30:], EMA_FAST)
    ema_slow = ema(closes[-30:], EMA_SLOW)

    macd_line, macd_signal, macd_histogram = _macd(closes)
    roc3 = _roc(closes, 3)
    roc8 = _roc(closes, 8)
    rsi = _rsi(closes)
    atr = _atr(candles)

    required = (
        ema_fast, ema_slow, macd_line, macd_signal,
        macd_histogram, roc3, roc8, rsi, atr
    )

    if any(value is None for value in required):
        return {
            "ready": False,
            "direction": "WAIT",
            "reason": "Waiting for indicator calculations",
            "timeframe_seconds": TIMEFRAME_SECONDS,
            "settings": [EMA_FAST, EMA_SLOW, RSI_PERIOD, ATR_PERIOD],
            "bars": len(candles),
            "bar_end": bar_end,
            "model_version": MODEL,
            "source": "Coinbase Exchange completed 1m candles",
        }

    votes = {}

    # Trend has the highest weight.
    votes["ema"] = 2 if ema_fast > ema_slow else -2

    # MACD confirms or challenges the trend.
    votes["macd"] = (
        1 if macd_histogram > 0
        else -1 if macd_histogram < 0
        else 0
    )

    # Short-term price movement.
    votes["roc3"] = 1 if roc3 > 0 else -1 if roc3 < 0 else 0
    votes["roc8"] = 1 if roc8 > 0 else -1 if roc8 < 0 else 0

    # RSI extremes are neutral.
    # This avoids treating an extremely overbought or oversold market
    # as automatic confirmation in the same direction.
    if 55 <= rsi <= 75:
        votes["rsi"] = 1
    elif 25 <= rsi <= 45:
        votes["rsi"] = -1
    else:
        votes["rsi"] = 0

    score = sum(votes.values())
    max_score = 6

    if score >= 3:
        direction = "UP"
    elif score <= -3:
        direction = "DOWN"
    else:
        direction = "WAIT"

    strength = round(abs(score) / max_score * 100.0, 1)

    if direction == "WAIT":
        reason = f"Mixed short-term confluence: {score:+d}/6"
    else:
        reason = f"{direction} short-term confluence: {score:+d}/6"

    spread_pct = ((ema_fast - ema_slow) / closes[-1]) * 100.0

    return {
        "ready": True,
        "direction": direction,
        "reason": reason,
        "timeframe_seconds": TIMEFRAME_SECONDS,
        "settings": [EMA_FAST, EMA_SLOW, RSI_PERIOD, ATR_PERIOD],
        "bars": len(candles),
        "bar_end": bar_end,

        # Compatibility fields used by the existing dashboard.
        "tenkan": ema_fast,
        "kijun": ema_slow,
        "cloud_a": ema_fast,
        "cloud_b": ema_slow,
        "cloud_top": max(ema_fast, ema_slow),
        "cloud_bottom": min(ema_fast, ema_slow),
        "projected_a": ema_fast,
        "projected_b": ema_slow,
        "close": closes[-1],

        "price_position": (
            "above" if closes[-1] > ema_slow
            else "below" if closes[-1] < ema_slow
            else "at"
        ),
        "tk_alignment": (
            "bullish" if ema_fast > ema_slow
            else "bearish" if ema_fast < ema_slow
            else "neutral"
        ),
        "current_cloud": (
            "bullish" if ema_fast > ema_slow
            else "bearish" if ema_fast < ema_slow
            else "neutral"
        ),
        "projected_cloud": (
            "bullish" if ema_fast > ema_slow
            else "bearish" if ema_fast < ema_slow
            else "neutral"
        ),
        "chikou": "aligned" if direction != "WAIT" else "mixed",
        "tk_cross": "none",
        "score": score,
        "max_score": max_score,
        "strength": strength,

        "research_features": {
            "ema5": ema_fast,
            "ema13": ema_slow,
            "ema_spread_pct": round(spread_pct, 5),
            "macd": macd_line,
            "macd_signal": macd_signal,
            "macd_histogram": macd_histogram,
            "macd_histogram_pct": round(
                macd_histogram / closes[-1] * 100.0, 6
            ),
            "roc3_pct": round(roc3, 5),
            "roc8_pct": round(roc8, 5),
            "rsi7": round(rsi, 2),
            "atr14": atr,
            "atr14_pct": round(atr / closes[-1] * 100.0, 5),
            "votes": votes,
            "use_for_live_signal": True,
        },

        "attempted_at": now,
        "retrieved_at": now,
        "error": None,
        "model_version": MODEL,
        "source": "Coinbase Exchange completed 1m candles",
    }


def current_contract(
    symbol,
    series,
    market,
    momentum,
    cloud,
    spot,
    spot_updated,
    now,
    spot_error=None,
    market_error=None,
    fresh_seconds=45,
):
    """Evaluate a live official Kalshi 15-minute contract."""

    now = int(now or time.time())
    spot = _number(spot)
    spot_updated = _timestamp(spot_updated)

    checks = []

    def add_check(label, passed, detail):
        checks.append({
            "label": label,
            "passed": bool(passed),
            "detail": detail,
        })

    def result(direction, reason, ticker=None, close_ts=None, open_ts=None):
        return {
            "direction": direction,
            "model_version": MODEL,
            "ticker": ticker,
            "close_ts": close_ts,
            "open_ts": open_ts,
            "reason": reason,
            "checks": checks,
        }

    ticker = market.get("ticker") if isinstance(market, dict) else None
    close_ts = _timestamp(market.get("close_ts")) if isinstance(market, dict) else None
    open_ts = _timestamp(market.get("open_ts")) if isinstance(market, dict) else None

    active = (
        isinstance(market, dict)
        and market.get("status") == "active"
        and bool(ticker)
        and close_ts is not None
        and open_ts is not None
        and close_ts > now
    )

    add_check(
        "Current official contract",
        active
        and market.get("market_type") == "binary"
        and market.get("strike_type") in ("greater", "greater_or_equal"),
        "Requires the matching active official 15-minute binary contract",
    )

    if not active:
        return result("WAIT", "Waiting: No active official contract", ticker, close_ts, open_ts)

    market_updated = _timestamp(
        market.get("updated_at", market.get("updated"))
    )
    market_fresh = (
        market_updated is not None
        and 0 <= now - market_updated <= fresh_seconds
        and not market_error
    )

    add_check(
        "Fresh Kalshi lookup",
        market_fresh,
        "Official market lookup must be fresh",
    )

    if not market_fresh:
        return result("WAIT", "Waiting: Kalshi market data is stale", ticker, close_ts, open_ts)

    recording_window = close_ts - now > 30
    add_check(
        "Recording window",
        recording_window,
        "No new calls during the final 30 seconds",
    )

    if not recording_window:
        return result("WAIT", "Waiting: Contract is too close to expiration", ticker, close_ts, open_ts)

    spot_fresh = (
        spot is not None
        and spot > 0
        and spot_updated is not None
        and 0 <= now - spot_updated <= fresh_seconds
        and not spot_error
    )

    add_check(
        "Fresh Coinbase spot",
        spot_fresh,
        "Spot price must be recent and valid",
    )

    if not spot_fresh:
        return result("WAIT", "Waiting: Coinbase spot data is stale", ticker, close_ts, open_ts)

    if not isinstance(cloud, dict) or not cloud.get("ready"):
        add_check(
            "Completed one-minute candles",
            False,
            "Waiting for a valid short-term confluence calculation",
        )
        return result("WAIT", "Waiting: Candle analysis is not ready", ticker, close_ts, open_ts)

    direction = cloud.get("direction")

    confluence_passed = direction in ("UP", "DOWN")
    add_check(
        "Completed one-minute candles",
        confluence_passed,
        cloud.get("reason", "Requires a directional short-term confluence"),
    )

    if not confluence_passed:
        return result("WAIT", "Waiting: Mixed short-term confluence", ticker, close_ts, open_ts)

    bar_end = _timestamp(cloud.get("bar_end"))
    candles = series if isinstance(series, list) else []

    current_round_bars = [
        candle for candle in candles
        if isinstance(candle, dict)
        and _timestamp(candle.get("time")) is not None
        and open_ts <= _timestamp(candle.get("time")) < now
        and _timestamp(candle.get("time")) + TIMEFRAME_SECONDS <= now
    ]

    round_passed = (
        len(current_round_bars) >= 2
        and bar_end is not None
        and 0 <= now - bar_end <= MAX_AGE
    )

    add_check(
        "Current-round candles",
        round_passed,
        "Requires at least two completed one-minute candles after contract open",
    )

    if not round_passed:
        return result("WAIT", "Waiting: Current contract candle history", ticker, close_ts, open_ts)

    momentum_direction = (
        momentum.get("direction")
        if isinstance(momentum, dict)
        else "WAIT"
    )

    momentum_conflict = momentum_direction in ("UP", "DOWN") and momentum_direction != direction

    # IMPORTANT V3 CHANGE:
    # Opposing momentum no longer vetoes a strong confluence signal.
    # It is disclosed as a caution instead.
    add_check(
        "Short-term momentum consistency",
        True,
        (
            f"Momentum opposes {direction}; confidence caution applied, "
            "but strong confluence is not automatically blocked"
            if momentum_conflict
            else "Momentum agrees with the short-term confluence or is neutral"
        ),
    )

    ema_slow = _number(cloud.get("kijun"))
    if ema_slow is None:
        ema_slow = _number(cloud.get("research_features", {}).get("ema13"))

    if direction == "UP":
        live_aligned = ema_slow is not None and spot > ema_slow
    else:
        live_aligned = ema_slow is not None and spot < ema_slow

    add_check(
        "Live price alignment",
        live_aligned,
        "Spot must remain on the called side of the short-term EMA trend",
    )

    if not live_aligned:
        return result("WAIT", "Waiting: Live price is against the EMA trend", ticker, close_ts, open_ts)

    target = _number(market.get("target"))
    candle_close = _number(cloud.get("close"))

    if direction == "UP":
        target_aligned = (
            target is not None
            and candle_close is not None
            and spot >= target
            and candle_close >= target
        )
        ask = _number(market.get("yes_ask_cents"))
    else:
        target_aligned = (
            target is not None
            and candle_close is not None
            and spot < target
            and candle_close < target
        )
        ask = _number(market.get("no_ask_cents"))

    add_check(
        "Contract target alignment",
        target_aligned,
        "Spot and completed candle close must be beyond the official target",
    )

    if not target_aligned:
        return result("WAIT", "Waiting: Price has not confirmed the contract target", ticker, close_ts, open_ts)

    quote_valid = ask is not None and 0 < ask < 100

    add_check(
        "Reference quote available",
        quote_valid,
        "Selected contract side must have a valid reference ask",
    )

    if not quote_valid:
        return result("WAIT", "Waiting: No valid contract-side quote", ticker, close_ts, open_ts)

    caution = " (momentum conflict)" if momentum_conflict else ""

    return result(
        direction,
        f"{direction} signal: {cloud.get('reason', 'confluence confirmed')}{caution}",
        ticker,
        close_ts,
        open_ts,
    )
