"""Closed-candle Ichimoku context and strict current-contract gate.

Directional calls require full 9/26/52 Ichimoku confirmation AND matching
short-term momentum. Research-only EMA/RSI/ATR diagnostics never vote.
"""
import math

PERIOD = 60
MIN_BARS = 78  # Span B from 26 bars ago is today's visible cloud.
MAX_AGE = 150
MODEL = "miri-current-confluence-v1"


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def _timestamp(value):
    result = _number(value)
    if result is None:
        return None
    if result > 10_000_000_000:
        result /= 1000
    return int(result)


def candles_from_response(raw, now):
    """Validate Coinbase [time, low, high, open, close, volume] buckets."""
    if not isinstance(raw, list):
        raise ValueError("Coinbase candles response must be a list")
    candles = {}
    for row in raw:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            raise ValueError("Malformed Coinbase candle")
        values = [_number(value) for value in row[:6]]
        if any(value is None for value in values):
            raise ValueError("Nonfinite candle value")
        timestamp, low, high, opened, close, volume = values
        if timestamp != int(timestamp) or int(timestamp) % PERIOD:
            raise ValueError("Candle timestamp is not minute-aligned")
        timestamp = int(timestamp)
        # Never include a forming/future bar; allow two seconds for publication.
        if timestamp + PERIOD > int(now) - 2:
            continue
        if (min(low, high, opened, close) <= 0 or low > min(opened, close)
                or high < max(opened, close) or low > high or volume < 0):
            raise ValueError("Invalid candle OHLC/volume")
        candle = {"ts": timestamp, "time": timestamp, "low": low,
                  "high": high, "open": opened, "close": close}
        if timestamp in candles and candles[timestamp] != candle:
            raise ValueError("Conflicting duplicate candle")
        candles[timestamp] = candle
    return [candles[key] for key in sorted(candles)][-180:]


def _midpoint(bars, end, length):
    window = bars[end - length + 1:end + 1]
    return (max(bar["high"] for bar in window)
            + min(bar["low"] for bar in window)) / 2.0


def _ema(values, period):
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1.0)
    result = float(values[0])
    for value in values[1:]:
        result = float(value) * alpha + result * (1.0 - alpha)
    return result


def _rsi(values, period=14):
    if len(values) <= period:
        return None
    changes = [values[i] - values[i - 1]
               for i in range(len(values) - period, len(values))]
    gains = sum(max(change, 0.0) for change in changes) / period
    losses = sum(max(-change, 0.0) for change in changes) / period
    if losses == 0:
        return 100.0 if gains > 0 else 50.0
    return 100.0 - 100.0 / (1.0 + gains / losses)


def _atr(bars, period=14):
    if len(bars) <= period:
        return None
    ranges = []
    for index in range(1, len(bars)):
        current = bars[index]
        previous_close = bars[index - 1]["close"]
        ranges.append(max(current["high"] - current["low"],
                          abs(current["high"] - previous_close),
                          abs(current["low"] - previous_close)))
    return sum(ranges[-period:]) / period if len(ranges) >= period else None


def analyze(candles, now):
    """Calculate genuine Ichimoku from completed, continuous 1m OHLC bars."""
    candles = candles if isinstance(candles, list) else []
    bars = []
    for candle in candles:
        if not isinstance(candle, dict):
            continue
        timestamp = _timestamp(candle.get("ts", candle.get("time")))
        low, high = _number(candle.get("low")), _number(candle.get("high"))
        opened, close = _number(candle.get("open")), _number(candle.get("close"))
        if timestamp is None or any(v is None for v in (low, high, close)):
            continue
        opened = close if opened is None else opened
        if (timestamp % PERIOD or min(low, high, opened, close) <= 0
                or low > min(opened, close) or high < max(opened, close)
                or low > high):
            continue
        bars.append({"ts": timestamp, "time": timestamp, "low": low,
                     "high": high, "open": opened, "close": close})
    bars.sort(key=lambda item: item["ts"])
    # De-duplicate identical bars, reject conflicting duplicate timestamps.
    unique = {}
    for bar in bars:
        old = unique.get(bar["ts"])
        if old is not None and old != bar:
            return {"ready": False, "direction": "WAIT", "bars": len(unique),
                    "reason": "Conflicting duplicate candle timestamps"}
        unique[bar["ts"]] = bar
    bars = [unique[key] for key in sorted(unique)][-180:]
    bar_end = bars[-1]["ts"] + PERIOD if bars else None
    result = {
        "ready": False, "direction": "WAIT", "timeframe_seconds": PERIOD,
        "settings": [9, 26, 52, 26], "bars": len(bars), "bar_end": bar_end,
        "model_version": MODEL,
        "source": "Coinbase Exchange completed 1m OHLC candles",
        "reason": "Need 78 consecutive completed one-minute candles",
    }
    if not bars:
        return result
    if bar_end > now or now - bar_end > MAX_AGE:
        result["reason"] = "Completed candles are stale or future-dated"
        return result
    if len(bars) < MIN_BARS:
        return result
    latest = bars[-MIN_BARS:]
    if any(current["ts"] - previous["ts"] != PERIOD
           for previous, current in zip(latest, latest[1:])):
        result["reason"] = "Gap in latest 78 candles; no bars are fabricated"
        return result

    last = len(latest) - 1
    tenkan = _midpoint(latest, last, 9)
    kijun = _midpoint(latest, last, 26)
    # Visible cloud at t uses Span A/B values calculated at t-26.
    cloud_a = (_midpoint(latest, last - 26, 9)
               + _midpoint(latest, last - 26, 26)) / 2.0
    cloud_b = _midpoint(latest, last - 26, 52)
    # Current Span A/B are plotted 26 bars forward; never use future values.
    projected_a = (tenkan + kijun) / 2.0
    projected_b = _midpoint(latest, last, 52)
    cloud_top, cloud_bottom = max(cloud_a, cloud_b), min(cloud_a, cloud_b)
    close = latest[-1]["close"]
    chikou_reference = latest[last - 26]
    position = ("above" if close > cloud_top else
                "below" if close < cloud_bottom else "inside")
    tk = "bullish" if tenkan > kijun else "bearish" if tenkan < kijun else "flat"
    cloud = ("bullish" if cloud_a > cloud_b else
             "bearish" if cloud_a < cloud_b else "flat")
    projected = ("bullish" if projected_a > projected_b else
                 "bearish" if projected_a < projected_b else "flat")
    chikou = ("bullish" if close > chikou_reference["high"] else
              "bearish" if close < chikou_reference["low"] else "blocked")
    previous_tenkan = _midpoint(latest, last - 1, 9)
    previous_kijun = _midpoint(latest, last - 1, 26)
    cross = ("bullish" if previous_tenkan <= previous_kijun and tenkan > kijun else
             "bearish" if previous_tenkan >= previous_kijun and tenkan < kijun else
             "none")
    up = (position == "above" and tk == cloud == projected == chikou == "bullish"
          and close > kijun)
    down = (position == "below" and tk == cloud == projected == chikou == "bearish"
            and close < kijun)
    direction = "UP" if up else "DOWN" if down else "WAIT"

    closes = [bar["close"] for bar in latest]
    ema9, ema21 = _ema(closes[-60:], 9), _ema(closes[-60:], 21)
    rsi14, atr14 = _rsi(closes), _atr(latest)
    spread = (100.0 * (ema9 / ema21 - 1.0)
              if ema9 is not None and ema21 else None)
    result.update(
        ready=True, direction=direction, tenkan=tenkan, kijun=kijun,
        cloud_a=cloud_a, cloud_b=cloud_b, cloud_top=cloud_top,
        cloud_bottom=cloud_bottom, projected_a=projected_a,
        projected_b=projected_b, close=close, price_position=position,
        tk_alignment=tk, current_cloud=cloud, projected_cloud=projected,
        chikou=chikou, tk_cross=cross,
        reason=("All five Ichimoku trend conditions align"
                if direction != "WAIT"
                else "Mixed, flat, or inside-cloud conditions; no full confirmation"),
        # These are research-only diagnostics. They do not vote in the signal.
        research_features={
            "ema9": ema9, "ema21": ema21,
            "ema_spread_pct": round(spread, 6) if spread is not None else None,
            "rsi14": round(rsi14, 2) if rsi14 is not None else None,
            "atr14": atr14,
            "atr14_pct": round(100.0 * atr14 / close, 6)
                if atr14 is not None and close > 0 else None,
            "use_for_live_signal": False,
        },
    )
    return result


def current_contract(symbol, series, market, momentum, cloud, spot,
                     spot_updated, now, spot_error=None, market_error=None,
                     fresh_seconds=45):
    """One conservative forecast for the exact active official contract."""
    checks = []
    result = {"direction": "WAIT", "model_version": MODEL, "ticker": None,
              "close_ts": None, "reason": "Waiting for current contract",
              "checks": checks}

    def check(label, passed, detail):
        checks.append({"label": label, "passed": bool(passed), "detail": detail})
        return bool(passed)

    market = market if isinstance(market, dict) else {}
    momentum = momentum if isinstance(momentum, dict) else {}
    cloud = cloud if isinstance(cloud, dict) else {}
    opened = _timestamp(market.get("open_ts"))
    closed = _timestamp(market.get("close_ts"))
    updated = _timestamp(market.get("updated_at"))
    spot = _number(spot)
    spot_updated = _timestamp(spot_updated)
    ticker = market.get("ticker")
    active = (
        isinstance(ticker, str) and ticker.startswith(series + "-")
        and opened is not None and closed is not None
        and 0 < closed - opened <= 900 and opened <= now < closed
        and market.get("status") in ("active", "open")
        and not market.get("result") and not market.get("is_provisional")
        and market.get("market_type") == "binary"
        and market.get("strike_type") in ("greater", "greater_or_equal")
    )
    check("Current official contract", active,
          "Requires a matching active binary 15-minute contract with supported rules")
    result.update(ticker=ticker if active else None,
                  close_ts=closed if active else None,
                  open_ts=opened if active else None)
    check("Fresh Kalshi lookup",
          not market_error and updated is not None
          and 0 <= now - updated <= fresh_seconds,
          market_error or "Last successful official market lookup must be fresh")
    check("Recording window", active and now < closed - 30,
          "No new calls or active entry display in the final 30 seconds")
    check("Fresh Coinbase spot",
          not spot_error and spot is not None and spot > 0
          and spot_updated is not None and 0 <= now - spot_updated <= fresh_seconds,
          spot_error or "Spot data must be recent and valid")

    end = _timestamp(cloud.get("bar_end"))
    cloud_ready = (bool(cloud.get("ready")) and not cloud.get("error")
                   and cloud.get("direction") in ("UP", "DOWN")
                   and end is not None and 0 <= now - end <= MAX_AGE)
    check("Completed Ichimoku candles", cloud_ready,
          cloud.get("error") or cloud.get("reason")
          or "Need 78 consecutive completed candles")
    check("Current-round candles",
          active and cloud_ready and end >= opened + 120,
          "Wait for at least two completed one-minute candles from this contract")

    direction = cloud.get("direction")
    momentum_direction = momentum.get("direction")
    check("Momentum and Ichimoku agreement",
          direction in ("UP", "DOWN") and momentum_direction == direction,
          "Momentum must agree with full Ichimoku confirmation; disagreement means WAIT")

    top, bottom = _number(cloud.get("cloud_top")), _number(cloud.get("cloud_bottom"))
    kijun = _number(cloud.get("kijun"))
    live_aligned = (
        spot is not None and top is not None and bottom is not None and kijun is not None
        and ((direction == "UP" and spot > max(top, kijun))
             or (direction == "DOWN" and spot < min(bottom, kijun)))
    )
    check("Live price still aligned", live_aligned,
          "Spot must remain beyond the visible cloud and Kijun on the confirmed side")

    target = _number(market.get("target"))
    candle_close = _number(cloud.get("close"))
    target_aligned = (
        target is not None and target > 0 and spot is not None
        and candle_close is not None
        and ((direction == "UP" and min(spot, candle_close) > target)
             or (direction == "DOWN" and max(spot, candle_close) < target))
    )
    check("Contract target alignment", target_aligned,
          "Coinbase spot and completed close must be beyond the official target; Coinbase is only a proxy")

    side = "yes" if direction == "UP" else "no"
    ask = _number(market.get(side + "_ask_cents"))
    check("Reference quote available", ask is not None and 0 < ask < 100,
          "Selected side needs a valid ask; this is not an executable price or value estimate")

    failures = [item["label"] for item in checks if not item["passed"]]
    result["reason"] = ("Waiting: " + ", ".join(failures) if failures
                        else "All momentum, Ichimoku and current-contract checks agree")
    if not failures:
        result.update(direction=direction, side=side.upper(), ask_cents=ask)
    return result
