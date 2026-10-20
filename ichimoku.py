"""Closed-candle Ichimoku context. No orders, probabilities, or future inputs."""
import math

PERIOD=60
MIN_BARS=78  # 52-period Span B observed 26 periods ago is today's cloud.
MAX_AGE=150
MODEL='momentum-v1-ichimoku-shadow-v1'


def candles_from_response(raw, now):
    """Validate Coinbase [time, low, high, open, close, volume] buckets.

    Ignore unclosed/future buckets and allow two seconds after bar end for
    publication. Never fill absent buckets or turn spot ticks into OHLC data.
    """
    if not isinstance(raw, list):
        raise ValueError('Coinbase candles response must be a list')
    candles={}
    for row in raw:
        if not isinstance(row, (list, tuple)) or len(row)<6:
            raise ValueError('Malformed Coinbase candle')
        values=[float(v) for v in row[:6]]
        if not all(math.isfinite(v) for v in values):
            raise ValueError('Nonfinite candle value')
        timestamp,low,high,opened,close,volume=values
        if timestamp!=int(timestamp) or timestamp % PERIOD:
            raise ValueError('Candle timestamp is not minute-aligned')
        if timestamp+PERIOD>now-2:
            continue
        if min(low,high,opened,close)<=0 or low>min(opened,close) or high<max(opened,close) or low>high or volume<0:
            raise ValueError('Invalid candle OHLC/volume')
        candle={'ts':int(timestamp),'low':low,'high':high,'open':opened,'close':close}
        if candle['ts'] in candles and candles[candle['ts']]!=candle:
            raise ValueError('Conflicting duplicate candle')
        candles[candle['ts']]=candle
    return [candles[k] for k in sorted(candles)][-180:]


def analyze(candles, now):
    result={'ready':False,'direction':'WAIT','timeframe_seconds':PERIOD,
            'settings':[9,26,52,26],'bars':len(candles),
            'reason':'Need 78 consecutive completed one-minute candles'}
    if not candles:
        return result
    result['bar_end']=candles[-1]['ts']+PERIOD
    if result['bar_end']>now or now-result['bar_end']>MAX_AGE:
        result['reason']='Completed candles are stale or future-dated'
        return result
    if len(candles)<MIN_BARS:
        return result
    bars=candles[-MIN_BARS:]
    if any(b['ts']-a['ts']!=PERIOD for a,b in zip(bars,bars[1:])):
        result['reason']='Gap in the latest 78 candles; no bars are fabricated'
        return result

    def midpoint(end,length):
        window=bars[end-length+1:end+1]
        return (max(b['high'] for b in window)+min(b['low'] for b in window))/2

    last=len(bars)-1
    tenkan=midpoint(last,9)
    kijun=midpoint(last,26)
    # The cloud under today's bar comes from calculations at t-26.
    cloud_a=(midpoint(last-26,9)+midpoint(last-26,26))/2
    cloud_b=midpoint(last-26,52)
    # These values are plotted 26 bars ahead, not under today's bar.
    projected_a=(tenkan+kijun)/2
    projected_b=midpoint(last,52)
    top=max(cloud_a,cloud_b);bottom=min(cloud_a,cloud_b)
    close=bars[-1]['close'];past=bars[last-26]
    position='above' if close>top else 'below' if close<bottom else 'inside'
    tk='bullish' if tenkan>kijun else 'bearish' if tenkan<kijun else 'flat'
    cloud='bullish' if cloud_a>cloud_b else 'bearish' if cloud_a<cloud_b else 'flat'
    projected='bullish' if projected_a>projected_b else 'bearish' if projected_a<projected_b else 'flat'
    # Chikou is today's close plotted at t-26. Compare to that historical
    # candle's entire high/low range, without reading any future prices.
    chikou='bullish' if close>past['high'] else 'bearish' if close<past['low'] else 'blocked'
    previous_tenkan=midpoint(last-1,9);previous_kijun=midpoint(last-1,26)
    cross='bullish' if previous_tenkan<=previous_kijun and tenkan>kijun else 'bearish' if previous_tenkan>=previous_kijun and tenkan<kijun else 'none'
    up=position=='above' and tk==cloud==projected==chikou=='bullish' and close>kijun
    down=position=='below' and tk==cloud==projected==chikou=='bearish' and close<kijun
    direction='UP' if up else 'DOWN' if down else 'WAIT'
    result.update(ready=True,direction=direction,tenkan=tenkan,kijun=kijun,
                  cloud_a=cloud_a,cloud_b=cloud_b,cloud_top=top,cloud_bottom=bottom,
                  projected_a=projected_a,projected_b=projected_b,close=close,
                  price_position=position,tk_alignment=tk,current_cloud=cloud,
                  projected_cloud=projected,chikou=chikou,tk_cross=cross,
                  reason='All five trend checks align' if up or down else 'Mixed, flat, or inside-cloud conditions; no full confirmation')
    return result


def confluence(momentum, cloud, now, spot_updated=None, spot_error=None):
    result={'direction':'WAIT','model_version':MODEL,'reason':'Ichimoku unavailable',
            'momentum_direction':momentum.get('direction','WAIT'),
            'ichimoku_direction':cloud.get('direction','WAIT')}
    end=cloud.get('bar_end')
    if not cloud.get('ready') or cloud.get('error') or end is None or not 0<=now-end<=MAX_AGE:
        result['reason']=cloud.get('error') or cloud.get('reason') or 'Ichimoku stale'
        if cloud.get('ready') and not cloud.get('error'):
            result['reason']='Ichimoku candles stale; combined analysis paused'
        return result
    if spot_error or spot_updated is None or not 0<=now-spot_updated<=45:
        result['reason']='Fresh spot momentum unavailable'
        return result
    direction=momentum.get('direction')
    if direction not in ('UP','DOWN'):
        result['reason']='Original momentum abstains'
    elif cloud.get('direction')!=direction:
        result['reason']='Momentum and Ichimoku do not fully agree'
    else:
        result.update(direction=direction,reason='Original momentum and all Ichimoku checks agree')
    return result
