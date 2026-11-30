"""Closed-candle Ichimoku context. No orders, probabilities, or future inputs."""
import math

PERIOD=60
MIN_BARS=78  # 52-period Span B observed 26 periods ago is today's cloud.
MAX_AGE=150
MODEL='miri-current-confluence-v1'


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
    # Additional features are recorded for research only. They do NOT change
    # the live UP/DOWN/WAIT decision until a walk-forward test validates them.
    closes=[b['close'] for b in bars]
    changes=[closes[i]-closes[i-1] for i in range(1,len(closes))]
    gains=[max(change,0.0) for change in changes[-14:]]
    losses=[max(-change,0.0) for change in changes[-14:]]
    avg_gain=sum(gains)/14
    avg_loss=sum(losses)/14
    rsi=100.0 if avg_loss==0 and avg_gain>0 else 50.0 if avg_gain==avg_loss==0 else 0.0 if avg_gain==0 else 100-(100/(1+avg_gain/avg_loss))
    def ema(values,period):
        alpha=2/(period+1)
        value=values[0]
        for item in values[1:]:value=alpha*item+(1-alpha)*value
        return value
    ema9=ema(closes[-min(len(closes),27):],9)
    ema21=ema(closes[-min(len(closes),63):],21)
    true_ranges=[]
    for i in range(1,len(bars)):
        b=bars[i];prev=bars[i-1]['close']
        true_ranges.append(max(b['high']-b['low'],abs(b['high']-prev),abs(b['low']-prev)))
    atr14=sum(true_ranges[-14:])/14
    ema_alignment='bullish' if ema9>ema21 else 'bearish' if ema9<ema21 else 'flat'
    result.update(ready=True,direction=direction,tenkan=tenkan,kijun=kijun,
                  cloud_a=cloud_a,cloud_b=cloud_b,cloud_top=top,cloud_bottom=bottom,
                  projected_a=projected_a,projected_b=projected_b,close=close,
                  price_position=position,tk_alignment=tk,current_cloud=cloud,
                  projected_cloud=projected,chikou=chikou,tk_cross=cross,
                  research_features={'ema9':ema9,'ema21':ema21,'ema_alignment':ema_alignment,
                   'rsi14':round(rsi,2),'atr14':atr14,'atr14_pct':round(100*atr14/close,5),
                   'rsi_zone':'overbought' if rsi>=70 else 'oversold' if rsi<=30 else 'neutral',
                   'use_for_live_signal':False},
                  reason='All five trend checks align' if up or down else 'Mixed, flat, or inside-cloud conditions; no full confirmation')
    return result


def current_contract(symbol, series, market, momentum, cloud, spot, spot_updated,
                     now, spot_error=None, market_error=None, fresh_seconds=45):
    """One conservative, contract-scoped forecast. No calibrated win-rate claim.

    Coinbase/target agreement is a proxy check, never a settlement substitute.
    Historical Ichimoku context is allowed, but two latest completed bars must
    fall inside the actual current market interval before a call is eligible.
    """
    checks=[]
    result={'direction':'WAIT','model_version':MODEL,'ticker':None,'close_ts':None,
            'reason':'Waiting for current contract','checks':checks}

    def check(label,passed,detail):
        checks.append({'label':label,'passed':bool(passed),'detail':detail})
        return bool(passed)

    market=market or {}
    opened=market.get('open_ts');closed=market.get('close_ts')
    ticker=market.get('ticker')
    numeric=lambda v:isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
    active=(isinstance(ticker,str) and ticker.startswith(series+'-')
            and numeric(opened) and numeric(closed) and 0<closed-opened<=900
            and opened<=now<closed and market.get('status') in ('active','open')
            and not market.get('result') and not market.get('is_provisional')
            and market.get('market_type')=='binary'
            and market.get('strike_type') in ('greater','greater_or_equal'))
    check('Current official contract',active,'Requires a matching, open binary 15-minute contract with supported rules')
    result.update(ticker=ticker if active else None,close_ts=closed if active else None,
                  open_ts=opened if active else None)
    updated=market.get('updated_at')
    check('Fresh Kalshi lookup',not market_error and numeric(updated) and 0<=now-updated<=fresh_seconds,
          market_error or 'Last successful official market lookup must be fresh')
    check('Recording window',active and now<closed-30,
          'No new calls or active entry display in the last 30 seconds')
    check('Fresh Coinbase spot',not spot_error and numeric(spot) and spot>0 and numeric(spot_updated) and 0<=now-spot_updated<=fresh_seconds,
          spot_error or 'Spot data must be recent and valid')
    end=cloud.get('bar_end')
    cloud_ready=cloud.get('ready') and not cloud.get('error') and numeric(end) and 0<=now-end<=MAX_AGE
    check('Completed Ichimoku candles',cloud_ready,cloud.get('error') or cloud.get('reason') or 'Need 78 consecutive completed candles')
    check('Current-round candles',active and cloud_ready and end>=opened+120,
          'Wait for at least two completed one-minute candles from this contract')
    direction=momentum.get('direction')
    check('Momentum and Ichimoku agreement',direction in ('UP','DOWN') and cloud_ready and cloud.get('direction')==direction,
          'Momentum, cloud position, Tenkan/Kijun, cloud ordering and Chikou must align')
    levels=[cloud.get(k) for k in ('cloud_top','cloud_bottom','kijun')]
    live_aligned=numeric(spot) and all(numeric(v) for v in levels) and (
        direction=='UP' and spot>max(levels[0],levels[2]) or
        direction=='DOWN' and spot<min(levels[1],levels[2]))
    check('Live price still aligned',live_aligned,'Spot must remain beyond the cloud and Kijun on the confirmed side')
    target=market.get('target');candle_close=cloud.get('close')
    target_aligned=all(numeric(v) and v>0 for v in (target,spot,candle_close)) and (
        direction=='UP' and min(spot,candle_close)>target or
        direction=='DOWN' and max(spot,candle_close)<target)
    check('Contract target alignment',target_aligned,
          'Both Coinbase spot and the completed close must be on the called side of the official target; Coinbase is a proxy')
    side='yes' if direction=='UP' else 'no'
    ask=market.get(side+'_ask_cents')
    check('Reference quote available',numeric(ask) and 0<ask<100,
          'Selected side needs a valid ask; this is not an executable price or an estimate of value')
    failures=[c['label'] for c in checks if not c['passed']]
    result['reason']='Waiting: '+', '.join(failures) if failures else 'All momentum, Ichimoku and current-contract checks agree'
    if not failures:
        result.update(direction=direction,side=side.upper(),ask_cents=ask)
    return result
