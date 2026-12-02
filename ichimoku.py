
"""Miri short-horizon trend model for 15-minute BTC/ETH contracts.
Uses completed Coinbase 1-minute candles only. No orders or probabilities.
"""
import math

PERIOD = 60
MIN_BARS = 30
MAX_AGE = 150
MODEL = 'miri-15m-confluence-v2'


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
