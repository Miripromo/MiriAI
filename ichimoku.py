
"""Miri short-horizon trend model for 15-minute BTC/ETH contracts.
Uses completed Coinbase 1-minute candles only. No orders or probabilities.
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

PERIOD = 60
MIN_BARS = 30
MAX_AGE = 150
MODEL = 'miri-15m-confluence-v2'

def _timestamp(value):
    result = _number(value)
    if result is None:
        return None
    if result > 10_000_000_000:
        result /= 1000
    return int(result)

def candles_from_response(raw, now):
    if not isinstance(raw, list):
        raise ValueError('Coinbase candles response must be a list')

    candles = {}
    for row in raw:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            raise ValueError('Malformed Coinbase candle')

        values = [float(v) for v in row[:6]]
        if not all(math.isfinite(v) for v in values):
            raise ValueError('Nonfinite candle value')

        timestamp, low, high, opened, close, volume = values

        if timestamp != int(timestamp) or timestamp % PERIOD:
            raise ValueError('Candle timestamp is not minute-aligned')

        # Never use an unfinished candle.
        if timestamp + PERIOD > now - 2:
            continue

        if (
            min(low, high, opened, close) <= 0
            or low > min(opened, close)
            or high < max(opened, close)
            or low > high
            or volume < 0
        ):
            raise ValueError('Invalid candle OHLC/volume')

        candle = {
            'ts': int(timestamp),
            'low': low,
            'high': high,
            'open': opened,
            'close': close
        }

        if timestamp in candles and candles[timestamp] != candle:
            raise ValueError('Conflicting duplicate candle')

        candles[int(timestamp)] = candle

    return [candles[k] for k in sorted(candles)][-180:]


def ema(values, period):
    if not values:
        return 0.0

    alpha = 2.0 / (period + 1)
    result = values[0]

    for value in values[1:]:
        result = alpha * value + (1 - alpha) * result

    return result


def analyze(candles, now):
    result = {
        'ready': False,
        'direction': 'WAIT',
        'timeframe_seconds': PERIOD,
        'settings': [5, 13, 7, 14],
        'bars': len(candles),
        'reason': 'Collecting completed one-minute candles'
    }

    if not candles:
        return result

    result['bar_end'] = candles[-1]['ts'] + PERIOD

    if result['bar_end'] > now or now - result['bar_end'] > MAX_AGE:
        result['reason'] = 'Completed candles are stale or future-dated'
        return result

    if len(candles) < MIN_BARS:
        result['reason'] = f'Need {MIN_BARS} completed candles; have {len(candles)}'
        return result

    bars = candles[-MIN_BARS:]

    if any(
        b['ts'] - a['ts'] != PERIOD
        for a, b in zip(bars, bars[1:])
    ):
        result['reason'] = 'Gap in recent candles; waiting for continuous data'
        return result

    closes = [b['close'] for b in bars]
    last = closes[-1]

    # Short-horizon moving averages.
    ema5 = ema(closes[-20:], 5)
    ema13 = ema(closes[-30:], 13)

    # MACD adapted for short-duration contracts: 5 / 13 / 4.
    macd_values = []
    for index in range(len(closes)):
        history = closes[:index + 1]
        macd_values.append(
            ema(history[-20:], 5) - ema(history[-30:], 13)
        )

    macd_line = macd_values[-1]
    macd_signal = ema(macd_values[-20:], 4)
    macd_hist = macd_line - macd_signal

    # Short-term rate of change.
    roc3 = 100 * (last / closes[-4] - 1)
    roc8 = 100 * (last / closes[-9] - 1)

    # RSI using the latest seven completed price changes.
    changes = [
        closes[i] - closes[i - 1]
        for i in range(1, len(closes))
    ][-7:]

    gains = [max(v, 0) for v in changes]
    losses = [max(-v, 0) for v in changes]

    avg_gain = sum(gains) / 7
    avg_loss = sum(losses) / 7

    if avg_loss == 0 and avg_gain > 0:
        rsi = 100.0
    elif avg_gain == 0 and avg_loss == 0:
        rsi = 50.0
    elif avg_gain == 0:
        rsi = 0.0
    else:
        rsi = 100 - (100 / (1 + avg_gain / avg_loss))

    # ATR 14 measures recent volatility.
    true_ranges = []

    for index in range(1, len(bars)):
        current = bars[index]
        previous_close = bars[index - 1]['close']

        true_ranges.append(max(
            current['high'] - current['low'],
            abs(current['high'] - previous_close),
            abs(current['low'] - previous_close)
        ))

    atr14 = sum(true_ranges[-14:]) / 14
    atr_pct = 100 * atr14 / last

    # Weighted directional voting.
    # EMA trend receives extra weight; other indicators confirm it.
    votes = {
        'ema': 0,
        'macd': 0,
        'roc3': 0,
        'roc8': 0,
        'rsi': 0
    }

    ema_spread_pct = 100 * (ema5 / ema13 - 1)

    if ema_spread_pct > 0.005:
        votes['ema'] = 2
    elif ema_spread_pct < -0.005:
        votes['ema'] = -2

    macd_pct = 100 * macd_hist / last

    if macd_pct > 0.0003:
        votes['macd'] = 1
    elif macd_pct < -0.0003:
        votes['macd'] = -1

    if roc3 > 0.008:
        votes['roc3'] = 1
    elif roc3 < -0.008:
        votes['roc3'] = -1

    if roc8 > 0.015:
        votes['roc8'] = 1
    elif roc8 < -0.015:
        votes['roc8'] = -1

    if rsi > 53:
        votes['rsi'] = 1
    elif rsi < 47:
        votes['rsi'] = -1

    score = sum(votes.values())

    direction = (
        'UP' if score >= 3
        else 'DOWN' if score <= -3
        else 'WAIT'
    )

    trend = (
        'bullish' if ema5 > ema13
        else 'bearish' if ema5 < ema13
        else 'flat'
    )

    result.update(
        ready=True,
        direction=direction,

        # Compatibility fields for the existing dashboard/backend.
        tenkan=ema5,
        kijun=ema13,
        cloud_a=ema5,
        cloud_b=ema13,
        cloud_top=ema13,
        cloud_bottom=ema13,
        projected_a=ema5,
        projected_b=ema13,
        close=last,
        price_position='above' if last > ema13 else 'below' if last < ema13 else 'at',
        tk_alignment=trend,
        current_cloud=trend,
        projected_cloud=trend,
        chikou='aligned' if direction != 'WAIT' else 'neutral',
        tk_cross='none',

        score=score,
        max_score=6,
        strength=round(abs(score) / 6 * 100, 1),
        reason=(
            f'{direction} short-term confluence: {score:+d}/6'
            if direction != 'WAIT'
            else f'Mixed short-term conditions: {score:+d}/6'
        ),

        research_features={
            'ema5': ema5,
            'ema13': ema13,
            'ema_spread_pct': round(ema_spread_pct, 5),
            'macd': macd_line,
            'macd_signal': macd_signal,
            'macd_histogram': macd_hist,
            'macd_histogram_pct': round(macd_pct, 6),
            'roc3_pct': round(roc3, 5),
            'roc8_pct': round(roc8, 5),
            'rsi7': round(rsi, 2),
            'atr14': atr14,
            'atr14_pct': round(atr_pct, 5),
            'votes': votes,
            'use_for_live_signal': True
        }
    )

    return result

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

def current_contract(
    symbol, series, market, momentum, cloud, spot, spot_updated,
    now, spot_error=None, market_error=None, fresh_seconds=45
):
    """One short-horizon forecast for the current official 15-minute contract."""

    checks = []

    result = {
        'direction': 'WAIT',
        'model_version': MODEL,
        'ticker': None,
        'close_ts': None,
        'reason': 'Waiting for current contract',
        'checks': checks
    }

    def check(label, passed, detail):
        checks.append({
            'label': label,
            'passed': bool(passed),
            'detail': detail
        })
        return bool(passed)

    market = market or {}

    opened = market.get('open_ts')
    closed = market.get('close_ts')
    ticker = market.get('ticker')

    numeric = lambda v: (
        isinstance(v, (int, float))
        and not isinstance(v, bool)
        and math.isfinite(v)
    )

    active = (
        isinstance(ticker, str)
        and ticker.startswith(series + '-')
        and numeric(opened)
        and numeric(closed)
        and 0 < closed - opened <= 900
        and opened <= now < closed
        and market.get('status') in ('active', 'open')
        and not market.get('result')
        and not market.get('is_provisional')
        and market.get('market_type') == 'binary'
        and market.get('strike_type') in ('greater', 'greater_or_equal')
    )

    check(
        'Current official contract',
        active,
        'Requires the matching active official 15-minute binary contract'
    )

    result.update(
        ticker=ticker if active else None,
        close_ts=closed if active else None,
        open_ts=opened if active else None
    )

    updated = market.get('updated_at')

    check(
        'Fresh Kalshi lookup',
        not market_error and numeric(updated)
        and 0 <= now - updated <= fresh_seconds,
        market_error or 'Official market lookup must be fresh'
    )

    check(
        'Recording window',
        active and now < closed - 30,
        'No new calls during the final 30 seconds'
    )

    check(
        'Fresh Coinbase spot',
        not spot_error and numeric(spot) and spot > 0
        and numeric(spot_updated)
        and 0 <= now - spot_updated <= fresh_seconds,
        spot_error or 'Spot price must be recent and valid'
    )

    end = cloud.get('bar_end')

    cloud_ready = (
        cloud.get('ready')
        and not cloud.get('error')
        and numeric(end)
        and 0 <= now - end <= MAX_AGE
    )

    check(
        'Completed one-minute candles',
        cloud_ready,
        cloud.get('error') or cloud.get('reason')
        or 'Waiting for completed candles'
    )

    check(
        'Current-round candles',
        active and cloud_ready and end >= opened + 120,
        'Requires at least two completed one-minute candles after contract open'
    )

    direction = cloud.get('direction')
    momentum_direction = momentum.get('direction')

    # Neutral momentum no longer blocks a valid short-horizon trend.
    # Strongly opposing momentum still blocks the call.
    momentum_consistent = (
        direction in ('UP', 'DOWN')
        and momentum_direction != (
            'DOWN' if direction == 'UP' else 'UP'
        )
    )

    check(
        'Short-term momentum consistency',
        momentum_consistent,
        'Neutral momentum is allowed; opposing momentum blocks the call'
    )

    levels = [
        cloud.get('cloud_top'),
        cloud.get('cloud_bottom'),
        cloud.get('kijun')
    ]

    live_aligned = (
        numeric(spot)
        and all(numeric(v) for v in levels)
        and (
            direction == 'UP' and spot > max(levels)
            or direction == 'DOWN' and spot < min(levels)
        )
    )

    check(
        'Live price alignment',
        live_aligned,
        'Spot must remain on the called side of the short-term EMA trend'
    )

    target = market.get('target')
    candle_close = cloud.get('close')

    target_aligned = (
        all(numeric(v) and v > 0 for v in (target, spot, candle_close))
        and (
            direction == 'UP'
            and min(spot, candle_close) > target
            or direction == 'DOWN'
            and max(spot, candle_close) < target
        )
    )

    check(
        'Contract target alignment',
        target_aligned,
        'Spot and completed candle close must be beyond the official target'
    )

    side = 'yes' if direction == 'UP' else 'no'
    ask = market.get(side + '_ask_cents')

    check(
        'Reference quote available',
        numeric(ask) and 0 < ask < 100,
        'Selected contract side must have a valid reference ask'
    )

    failures = [c['label'] for c in checks if not c['passed']]

    result['reason'] = (
        'Waiting: ' + ', '.join(failures)
        if failures
        else 'Short-horizon trend and current-contract checks agree'
    )

    if not failures:
        result.update(
            direction=direction,
            side=side.upper(),
            ask_cents=ask
        )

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
