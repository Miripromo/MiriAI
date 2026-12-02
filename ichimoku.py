"""Miri short-horizon confluence model for official 15-minute BTC/ETH markets.

Uses completed Coinbase one-minute candles and read-only Kalshi market data.
Signals are directional research labels, not calibrated probabilities or orders.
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


def candles_from_response(raw, now):
    """Normalize Coinbase [time, low, high, open, close, volume] rows."""
    if not isinstance(raw, list):
        raise ValueError("Coinbase candles response must be a list")

    candles = {}
    for row in raw:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            raise ValueError("Malformed Coinbase candle")
        values = [_number(value) for value in row[:6]]
        if any(value is None for value in values):
            raise ValueError("Nonfinite Coinbase candle value")

        timestamp, low, high, opened, close, volume = values
        if timestamp != int(timestamp) or int(timestamp) % TIMEFRAME_SECONDS:
            raise ValueError("Candle timestamp is not minute-aligned")
        timestamp = int(timestamp)

        # Exclude the currently forming candle.
        if timestamp + TIMEFRAME_SECONDS > int(now) - 2:
            continue
        if (
            min(low, high, opened, close) <= 0
            or low > min(opened, close)
            or high < max(opened, close)
            or low > high
            or volume < 0
        ):
            raise ValueError("Invalid candle OHLC/volume")

        candle = {
            "time": timestamp,
            "ts": timestamp,
            "low": low,
            "high": high,
            "open": opened,
            "close": close,
            "volume": volume,
        }
        if timestamp in candles and candles[timestamp] != candle:
            raise ValueError("Conflicting duplicate candle")
        candles[timestamp] = candle

    return [candles[key] for key in sorted(candles)][-180:]


def ema(values, period):
    if not values or period <= 0:
        return None
    multiplier = 2.0 / (period + 1.0)
    result = float(values[0])
    for value in values[1:]:
        result = float(value) * multiplier + result * (1.0 - multiplier)
    return result


def _rsi(values, period=RSI_PERIOD):
    if len(values) <= period:
        return None
    changes = [
        values[index] - values[index - 1]
        for index in range(len(values) - period, len(values))
    ]
    average_gain = sum(max(change, 0.0) for change in changes) / period
    average_loss = sum(max(-change, 0.0) for change in changes) / period
    if average_loss == 0:
        return 100.0 if average_gain > 0 else 50.0
    return 100.0 - 100.0 / (1.0 + average_gain / average_loss)


def _atr(candles, period=ATR_PERIOD):
    if len(candles) <= period:
        return None
    ranges = []
    for index in range(1, len(candles)):
        current = candles[index]
        previous_close = candles[index - 1]["close"]
        ranges.append(max(
            current["high"] - current["low"],
            abs(current["high"] - previous_close),
            abs(current["low"] - previous_close),
        ))
    return sum(ranges[-period:]) / period if len(ranges) >= period else None


def _roc(values, periods):
    if len(values) <= periods or values[-periods - 1] == 0:
        return None
    return (values[-1] / values[-periods - 1] - 1.0) * 100.0


def _macd(values):
    if len(values) < 30:
        return None, None, None
    line_values = []
    for index in range(len(values)):
        history = values[:index + 1]
        fast = ema(history[-20:], EMA_FAST)
        slow = ema(history[-30:], EMA_SLOW)
        if fast is not None and slow is not None:
            line_values.append(fast - slow)
    if not line_values:
        return None, None, None
    line = line_values[-1]
    signal = ema(line_values, 4)
    return line, signal, (line - signal) if signal is not None else None


def analyze(candles, now=None):
    """Return a dashboard-compatible analysis of completed one-minute candles."""
    now = int(now or time.time())
    candles = candles if isinstance(candles, list) else []
    candles = sorted(
        [c for c in candles if isinstance(c, dict)],
        key=lambda candle: _timestamp(candle.get("time", candle.get("ts"))) or 0,
    )
    normalized = []
    for candle in candles:
        timestamp = _timestamp(candle.get("time", candle.get("ts")))
        close = _number(candle.get("close"))
        high = _number(candle.get("high"))
        low = _number(candle.get("low"))
        if timestamp is None or close is None or high is None or low is None:
            continue
        normalized.append({
            "time": timestamp, "ts": timestamp,
            "open": _number(candle.get("open"), close),
            "high": high, "low": low, "close": close,
        })
    candles = normalized[-180:]
    bar_end = candles[-1]["time"] + TIMEFRAME_SECONDS if candles else None

    base = {
        "ready": False,
        "direction": "WAIT",
        "timeframe_seconds": TIMEFRAME_SECONDS,
        "settings": [EMA_FAST, EMA_SLOW, RSI_PERIOD, ATR_PERIOD],
        "bars": len(candles),
        "bar_end": bar_end,
        "model_version": MODEL,
        "source": "Coinbase Exchange completed 1m candles",
    }
    if len(candles) < MIN_BARS:
        base["reason"] = f"Need {MIN_BARS} completed candles; have {len(candles)}"
        return base
    if bar_end is None or bar_end > now or now - bar_end > MAX_AGE:
        base["reason"] = "Completed candle data is stale or future-dated"
        return base

    recent = candles[-MIN_BARS:]
    if any(
        current["time"] - previous["time"] != TIMEFRAME_SECONDS
        for previous, current in zip(recent, recent[1:])
    ):
        base["reason"] = "Gap in recent candles; waiting for continuous data"
        return base

    closes = [candle["close"] for candle in candles]
    last = closes[-1]
    ema_fast = ema(closes[-30:], EMA_FAST)
    ema_slow = ema(closes[-30:], EMA_SLOW)
    macd_line, macd_signal, macd_hist = _macd(closes)
    roc3, roc8 = _roc(closes, 3), _roc(closes, 8)
    rsi, atr = _rsi(closes), _atr(candles)
    required = (ema_fast, ema_slow, macd_line, macd_signal, macd_hist, roc3, roc8, rsi, atr)
    if any(value is None for value in required) or last <= 0:
        base["reason"] = "Waiting for indicator calculations"
        return base

    votes = {"ema": 0, "macd": 0, "roc3": 0, "roc8": 0, "rsi": 0}
    spread_pct = 100.0 * (ema_fast / ema_slow - 1.0) if ema_slow else 0.0
    if spread_pct > 0.005:
        votes["ema"] = 2
    elif spread_pct < -0.005:
        votes["ema"] = -2
    macd_pct = 100.0 * macd_hist / last
    if macd_pct > 0.0003:
        votes["macd"] = 1
    elif macd_pct < -0.0003:
        votes["macd"] = -1
    if roc3 > 0.008:
        votes["roc3"] = 1
    elif roc3 < -0.008:
        votes["roc3"] = -1
    if roc8 > 0.015:
        votes["roc8"] = 1
    elif roc8 < -0.015:
        votes["roc8"] = -1
    if rsi > 53:
        votes["rsi"] = 1
    elif rsi < 47:
        votes["rsi"] = -1

    score = sum(votes.values())
    direction = "UP" if score >= 3 else "DOWN" if score <= -3 else "WAIT"
    trend = "bullish" if ema_fast > ema_slow else "bearish" if ema_fast < ema_slow else "neutral"
    base.update({
        "ready": True,
        "direction": direction,
        "reason": (
            f"{direction} short-term confluence: {score:+d}/6"
            if direction != "WAIT" else f"Mixed short-term conditions: {score:+d}/6"
        ),
        "tenkan": ema_fast,
        "kijun": ema_slow,
        "cloud_a": ema_fast,
        "cloud_b": ema_slow,
        "cloud_top": max(ema_fast, ema_slow),
        "cloud_bottom": min(ema_fast, ema_slow),
        "projected_a": ema_fast,
        "projected_b": ema_slow,
        "close": last,
        "price_position": "above" if last > ema_slow else "below" if last < ema_slow else "at",
        "tk_alignment": trend,
        "current_cloud": trend,
        "projected_cloud": trend,
        "chikou": "aligned" if direction != "WAIT" else "mixed",
        "tk_cross": "none",
        "score": score,
        "max_score": 6,
        "strength": round(abs(score) / 6.0 * 100.0, 1),
        "research_features": {
            "ema5": ema_fast, "ema13": ema_slow,
            "ema_spread_pct": round(spread_pct, 5),
            "macd": macd_line, "macd_signal": macd_signal,
            "macd_histogram": macd_hist,
            "macd_histogram_pct": round(macd_pct, 6),
            "roc3_pct": round(roc3, 5), "roc8_pct": round(roc8, 5),
            "rsi7": round(rsi, 2), "atr14": atr,
            "atr14_pct": round(100.0 * atr / last, 5),
            "votes": votes, "use_for_live_signal": True,
        },
        "attempted_at": now,
        "retrieved_at": now,
        "error": None,
    })
    return base


def current_contract(
    symbol, candles, market, momentum, cloud, spot, spot_updated,
    now, spot_error=None, market_error=None, fresh_seconds=45,
):
    """Evaluate one active official 15-minute contract using live feeds."""
    now = int(now or time.time())
    market = market if isinstance(market, dict) else {}
    momentum = momentum if isinstance(momentum, dict) else {}
    cloud = cloud if isinstance(cloud, dict) else {}
    spot = _number(spot)
    spot_updated = _timestamp(spot_updated)
    checks = []

    def add_check(label, passed, detail):
        checks.append({"label": label, "passed": bool(passed), "detail": detail})

    ticker = market.get("ticker")
    opened = _timestamp(market.get("open_ts"))
    closed = _timestamp(market.get("close_ts"))
    updated = _timestamp(market.get("updated_at", market.get("updated")))
    active = (
        isinstance(ticker, str)
        and ticker.startswith(str(symbol) + "-") is False
    )
    # The series ticker (e.g. KXBTC15M) is checked by the caller's market
    # discovery; validate contract shape/status/timing here.
    active = (
        isinstance(ticker, str) and bool(ticker)
        and opened is not None and closed is not None
        and 0 < closed - opened <= 900 and opened <= now < closed
        and market.get("status") in ("active", "open")
        and not market.get("result") and not market.get("is_provisional")
        and market.get("market_type") == "binary"
        and market.get("strike_type") in ("greater", "greater_or_equal")
    )
    add_check("Current official contract", active,
              "Requires the active official 15-minute binary contract")
    add_check("Fresh Kalshi lookup",
              updated is not None and 0 <= now - updated <= fresh_seconds and not market_error,
              market_error or "Official market lookup must be fresh")
    add_check("Recording window", active and closed is not None and now < closed - 30,
              "No new calls during the final 30 seconds")
    add_check("Fresh Coinbase spot",
              spot is not None and spot > 0 and spot_updated is not None
              and 0 <= now - spot_updated <= fresh_seconds and not spot_error,
              spot_error or "Spot price must be recent and valid")

    direction = cloud.get("direction")
    bar_end = _timestamp(cloud.get("bar_end"))
    cloud_ready = bool(cloud.get("ready")) and direction in ("UP", "DOWN") and bar_end is not None
    add_check("Completed one-minute candles",
              cloud_ready and 0 <= now - bar_end <= MAX_AGE,
              cloud.get("reason") or "Requires a fresh directional candle analysis")

    candle_times = [
        _timestamp(candle.get("time", candle.get("ts")))
        for candle in (candles if isinstance(candles, list) else [])
        if isinstance(candle, dict)
    ]
    current_round = [
        timestamp for timestamp in candle_times
        if timestamp is not None and opened is not None
        and opened <= timestamp and timestamp + TIMEFRAME_SECONDS <= now
    ]
    round_ok = (
        active and cloud_ready and len(current_round) >= 2
        and bar_end is not None and bar_end >= opened + 120
    )
    add_check("Current-round candles", round_ok,
              "Requires at least two completed one-minute candles after contract open")

    momentum_direction = momentum.get("direction", "WAIT")
    momentum_conflict = momentum_direction in ("UP", "DOWN") and momentum_direction != direction
    add_check("Short-term momentum consistency", direction in ("UP", "DOWN"),
              (f"Momentum opposes {direction}; caution only" if momentum_conflict
               else "Momentum agrees with the confluence or is neutral"))

    ema_slow = _number(cloud.get("kijun"))
    if ema_slow is None:
        features = cloud.get("research_features")
        ema_slow = _number(features.get("ema13")) if isinstance(features, dict) else None
    live_aligned = (
        spot is not None and ema_slow is not None
        and ((direction == "UP" and spot > ema_slow)
             or (direction == "DOWN" and spot < ema_slow))
    )
    add_check("Live price alignment", live_aligned,
              "Spot must remain on the called side of the short-term EMA trend")

    target = _number(market.get("target"))
    candle_close = _number(cloud.get("close"))
    if direction == "UP":
        target_aligned = target is not None and candle_close is not None and spot is not None and spot >= target and candle_close >= target
        ask = _number(market.get("yes_ask_cents"))
        side = "YES"
    else:
        target_aligned = target is not None and candle_close is not None and spot is not None and spot < target and candle_close < target
        ask = _number(market.get("no_ask_cents"))
        side = "NO"
    add_check("Contract target alignment", target_aligned,
              "Spot and completed candle close must be beyond the published market target")
    add_check("Reference quote available", ask is not None and 0 < ask < 100,
              "Selected contract side must have a valid reference ask")

    failures = [item["label"] for item in checks if not item["passed"]]
    result = {
        "direction": "WAIT",
        "model_version": MODEL,
        "ticker": ticker if active else None,
        "close_ts": closed if active else None,
        "open_ts": opened if active else None,
        "reason": "Waiting: " + ", ".join(failures) if failures else "Current-contract checks passed",
        "checks": checks,
    }
    if not failures:
        result.update(direction=direction, side=side, ask_cents=ask)
        if momentum_conflict:
            result["reason"] += " (momentum conflict caution)"
    return result
