"""Private Telegram alerts for fresh, saved, currently confirmed calls.

Secrets stay in server environment variables. No public subscribe/send endpoint.
Telegram has no sendMessage idempotency key: uncertain sends are never retried
automatically, favoring a missed alert over duplicate trade prompts.
"""
import hashlib
import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

log=logging.getLogger('miri.alerts')
MAX_ALERT_AGE=60
POLL_SECONDS=5


def settings():
    token=os.getenv('TELEGRAM_BOT_TOKEN','').strip()
    chat=os.getenv('TELEGRAM_CHAT_ID','').strip()
    enabled=os.getenv('TELEGRAM_ALERTS_ENABLED','').lower()=='true'
    configured=bool(re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]{20,}',token) and re.fullmatch(r'[1-9][0-9]*',chat))
    return {'enabled':enabled,'configured':configured,'token':token,'chat_id':chat,
            'recipient_key':hashlib.sha256((token.split(':')[0]+':'+chat).encode()).hexdigest()}


def init(c):
    c.execute('''CREATE TABLE IF NOT EXISTS telegram_alerts(
     ticker TEXT NOT NULL, model_version TEXT NOT NULL, recipient_key TEXT NOT NULL,
     status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
     attempted_at INTEGER, sent_at INTEGER, message_id INTEGER,
     retry_at INTEGER, error_code TEXT,
     PRIMARY KEY(ticker,model_version,recipient_key))''')


def public_status(db_factory):
    config=settings()
    result={'enabled':config['enabled'],'configured':config['configured']}
    if not config['enabled'] or not config['configured']:
        return result
    with db_factory() as c:
        row=c.execute('SELECT status,attempted_at,sent_at,error_code FROM telegram_alerts WHERE recipient_key=? ORDER BY attempted_at DESC LIMIT 1',(config['recipient_key'],)).fetchone()
    if row:
        result['last']=dict(row)
    return result


def eligible(payload,symbol,now):
    x=payload.get('symbols',{}).get(symbol,{})
    signal=x.get('signal',{});call=x.get('current_call') or {};market=x.get('market') or {}
    direction=signal.get('direction');cloud=x.get('ichimoku') or {}
    if direction not in ('UP','DOWN') or direction!=call.get('direction'):
        return None
    try:
        if not (signal['ticker']==call['ticker']==market['ticker']
                and call['model_version']==signal['model_version']==payload['model_version']
                and call['close_ts']==signal['close_ts']==market['close_ts']
                and market['open_ts']<=call['created']<=now<call['close_ts']-30
                and 0<=now-call['created']<=MAX_ALERT_AGE
                and call['status']=='pending' and market['status'] in ('active','open')
                and not market.get('result') and not x.get('error') and not x.get('market_error')
                and 0<=now-payload['now']<=10
                and 0<=now-x['price_updated']<=payload['fresh_seconds']
                and 0<=now-market['updated_at']<=payload['fresh_seconds']
                and cloud['ready'] and not cloud.get('error') and 0<=now-cloud['bar_end']<=150
                and signal['checks'] and all(v['passed'] for v in signal['checks'])):
            return None
    except (KeyError,TypeError,ValueError):
        return None
    return call


def message(symbol,call,now):
    try:display_timezone=ZoneInfo('America/Chicago')
    except ZoneInfoNotFoundError:display_timezone=timezone.utc
    local=lambda value:datetime.fromtimestamp(value,display_timezone).strftime('%Y-%m-%d %I:%M:%S %p %Z')
    side='YES / UP' if call['direction']=='UP' else 'NO / DOWN'
    url='https://miri-ai.onrender.com/?'+urllib.parse.urlencode({'asset':symbol,'ticker':call['ticker']})
    return (f'MIRI · {symbol} · {side}\n'
            f'Contract: {call["ticker"]}\n'
            f'Time remaining at send: {max(0,call["close_ts"]-now)//60}m {max(0,call["close_ts"]-now)%60}s\n'
            f'Confirmed: {local(now)}\n'
            f'Contract ends: {local(call["close_ts"])}\n'
            f'Call window closes: {local(call["close_ts"]-30)}\n\n'
            'Momentum + Ichimoku checks passed. Conditions can change; '
            'open MIRI and confirm the same contract still has this call. '
            'Not a guaranteed win or an order.\n'+url)


def send(config,text):
    """Return only sanitized outcomes; exception URLs can contain the token."""
    body=json.dumps({'chat_id':config['chat_id'],'text':text,
                     'link_preview_options':{'is_disabled':True}}).encode()
    request=urllib.request.Request('https://api.telegram.org/bot'+config['token']+'/sendMessage',
        data=body,headers={'Content-Type':'application/json','User-Agent':'MiriAI-Alerts/1.0'},method='POST')
    try:
        with urllib.request.urlopen(request,timeout=8) as response:
            data=json.load(response)
        if data.get('ok') is True and isinstance(data.get('result',{}).get('message_id'),int):
            return {'status':'sent','message_id':data['result']['message_id']}
        return {'status':'unknown','error_code':'unconfirmed_response'}
    except urllib.error.HTTPError as e:
        # 429 explicitly rejects the request. Retrying this rejection is safe,
        # but a timeout/5xx could mean Telegram already accepted the message.
        if e.code==429:
            try:delay=int(json.load(e).get('parameters',{}).get('retry_after',30))
            except Exception:delay=30
            return {'status':'retry','retry_after':max(1,min(delay,3600)),'error_code':'rate_limited'}
        return {'status':'failed' if e.code in (400,401,403,404) else 'unknown',
                'error_code':'telegram_http_'+str(e.code)}
    except Exception:
        return {'status':'unknown','error_code':'delivery_unconfirmed'}


def dispatch(db_factory,payload_provider,config=None,clock=None,sender=None):
    config=settings() if config is None else config
    if not config['enabled'] or not config['configured']:
        return
    clock=clock or time.time;sender=sender or send
    for symbol in ('BTC','ETH'):
        now=int(clock());call=eligible(payload_provider(),symbol,now)
        if not call:
            continue
        key=(call['ticker'],call['model_version'],config['recipient_key'])
        # Claim persistently BEFORE network I/O. The same call cannot prompt
        # again after a restart or a WAIT -> confirmed oscillation.
        with db_factory() as c:
            claimed=c.execute('''INSERT OR IGNORE INTO telegram_alerts
             (ticker,model_version,recipient_key,status,attempts,attempted_at)
             VALUES(?,?,?,'sending',1,?)''',(*key,now)).rowcount
            if not claimed:
                claimed=c.execute('''UPDATE telegram_alerts SET status='sending',attempts=attempts+1,attempted_at=?
                 WHERE ticker=? AND model_version=? AND recipient_key=? AND status='retry' AND retry_at<=? AND attempts<3''',
                 (now,*key,now)).rowcount
        if not claimed:
            continue
        # Recheck the live model after reservation and before each actual send.
        now=int(clock());fresh=eligible(payload_provider(),symbol,now)
        if not fresh or (fresh['ticker'],fresh['direction'])!=(call['ticker'],call['direction']):
            outcome={'status':'skipped','error_code':'conditions_changed'}
        else:
            try:outcome=sender(config,message(symbol,call,now))
            except Exception:outcome={'status':'unknown','error_code':'delivery_unconfirmed'}
        status=outcome['status'];sent_at=int(clock()) if status=='sent' else None
        retry_at=now+outcome.get('retry_after',30) if status=='retry' else None
        with db_factory() as c:
            c.execute('''UPDATE telegram_alerts SET status=?,sent_at=?,message_id=?,retry_at=?,error_code=?
             WHERE ticker=? AND model_version=? AND recipient_key=?''',
             (status,sent_at,outcome.get('message_id'),retry_at,outcome.get('error_code'),*key))
        if status in ('unknown','failed'):
            log.warning('Telegram alert %s for %s (%s); no automatic resend',status,symbol,outcome.get('error_code'))


def worker(db_factory,payload_provider):
    while True:
        try:dispatch(db_factory,payload_provider)
        except Exception:
            # Never log exception text: network libraries can embed secret URLs.
            log.warning('Telegram alert worker failed; check server configuration and database')
        time.sleep(POLL_SECONDS)
