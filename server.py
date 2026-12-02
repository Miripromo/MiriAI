"""MIRI AI read-only Kalshi market monitor. Python standard library only."""
import json, os, sqlite3, threading, time, urllib.request, urllib.parse, logging, math
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import ichimoku
import telegram_alerts
import research_report

BASE=Path(__file__).resolve().parent
DATA=Path(os.getenv('DATA_DIR',str(BASE))); DATA.mkdir(parents=True,exist_ok=True)
DB=DATA/'miri.db'
PRODUCTS={'BTC':'BTC-USD','ETH':'ETH-USD'}
SERIES={'BTC':'KXBTC15M','ETH':'KXETH15M'}
KALSHI=os.getenv('KALSHI_API_BASE','https://api.elections.kalshi.com/trade-api/v2').rstrip('/')
STATE={}; LOCK=threading.Lock(); log=logging.getLogger('miri')
ICHIMOKU_STATE={}
POLL=max(5,int(os.getenv('POLL_SECONDS','10')))
STARTED=int(time.time())
FRESH=max(45,POLL*3)

@contextmanager
def db():
 c=sqlite3.connect(DB,timeout=20);c.row_factory=sqlite3.Row;c.execute('PRAGMA busy_timeout=20000')
 try:
  with c:yield c
 finally:c.close()

def init():
 with db() as c:
  c.execute('PRAGMA journal_mode=WAL')
  c.execute('CREATE TABLE IF NOT EXISTS samples(symbol TEXT,ts INTEGER,price REAL,PRIMARY KEY(symbol,ts))')
  c.execute('''CREATE TABLE IF NOT EXISTS predictions(
   ticker TEXT PRIMARY KEY, symbol TEXT NOT NULL, created INTEGER NOT NULL,
   lock_deadline INTEGER NOT NULL, close_ts INTEGER NOT NULL, direction TEXT NOT NULL,
   score REAL NOT NULL, model_version TEXT NOT NULL, reference_price REAL,
   status TEXT NOT NULL DEFAULT 'pending', result TEXT, verified_at INTEGER)''')
  c.execute('CREATE INDEX IF NOT EXISTS predictions_symbol_created ON predictions(symbol,created DESC)')
  c.execute('''CREATE TABLE IF NOT EXISTS ichimoku_assessments(
   ticker TEXT PRIMARY KEY, symbol TEXT NOT NULL, created INTEGER NOT NULL,
   model_version TEXT NOT NULL, direction TEXT NOT NULL, reason TEXT NOT NULL,
   evidence TEXT NOT NULL)''')
  c.execute('''CREATE TABLE IF NOT EXISTS contract_calls(
   ticker TEXT PRIMARY KEY, symbol TEXT NOT NULL, created INTEGER NOT NULL,
   lock_deadline INTEGER NOT NULL, close_ts INTEGER NOT NULL, direction TEXT NOT NULL,
   score REAL NOT NULL, model_version TEXT NOT NULL, reference_price REAL,
   status TEXT NOT NULL DEFAULT 'pending', result TEXT, verified_at INTEGER,
   evidence TEXT NOT NULL, settlement_evidence TEXT)''')
  telegram_alerts.init(c)

def collect_ichimoku(symbol):
 """Separate candle worker: slow/failed candle HTTP cannot block spot calls."""
 attempted=int(time.time())
 with LOCK:previous=dict(ICHIMOKU_STATE.get(symbol,{}))
 try:
  end=attempted//60*60
  iso=lambda value:datetime.fromtimestamp(value,timezone.utc).isoformat()
  raw=get_json('https://api.exchange.coinbase.com/products/'+PRODUCTS[symbol]+'/candles',
   {'granularity':60,'start':iso(end-180*60),'end':iso(end)})
  received=int(time.time())
  candles=ichimoku.candles_from_response(raw,attempted)
  state={**ichimoku.analyze(candles,received),'attempted_at':attempted,
   'retrieved_at':received,'error':None,'source':'Coinbase Exchange completed 1m candles',
   '_candles':candles}
 except Exception as e:
  state={**previous,'attempted_at':attempted,'error':str(e)}
  log.warning('Ichimoku candles %s: %s',symbol,e)
 with LOCK:ICHIMOKU_STATE[symbol]=state

def ichimoku_collector():
 while True:
  try:
   with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(collect_ichimoku,PRODUCTS))
  except Exception:log.exception('Ichimoku candle worker failed')
  # One historical-candle request per asset per minute, shortly after close.
  time.sleep(60-time.time()%60+3)

def evaluate(symbol,state,cloud,now):
 return ichimoku.current_contract(symbol,cloud.get('_candles',[]),state.get('market'),
  state.get('momentum',{}),cloud,state.get('price'),state.get('price_updated'),now,
  state.get('error'),state.get('market_error'),FRESH)

def get_json(url,params=None):
 if params:url+='?'+urllib.parse.urlencode(params)
 req=urllib.request.Request(url,headers={'User-Agent':'MiriAI-Research/1.0','Accept':'application/json'})
 with urllib.request.urlopen(req,timeout=10) as resp:return json.load(resp)

def coinbase(symbol):
 x=get_json('https://api.exchange.coinbase.com/products/'+PRODUCTS[symbol]+'/ticker')
 price=float(x['price'])
 if not math.isfinite(price) or price<=0:raise ValueError('Invalid Coinbase price')
 traded=ts(x.get('time'))
 if not traded or abs(time.time()-traded)>FRESH:raise ValueError('Coinbase trade timestamp is stale')
 return price

def indicators(values):
 if len(values)<12:return {'direction':'WAIT','score':0,'reason':'Collecting history','samples':len(values),'momentum_pct':None,'volatility_pct':None}
 last=values[-1];mom=100*(last/values[-6]-1)
 diffs=[100*(values[i]/values[i-1]-1) for i in range(1,len(values))]
 vol=(sum(x*x for x in diffs)/len(diffs))**.5
 trend=100*(last/(sum(values[-12:])/12)-1)
 signal=.65*mom+.35*trend
 strength=round(min(100,abs(signal)/max(.03,3*vol)*100),1)
 direction='WAIT' if strength<12 else 'UP' if signal>0 else 'DOWN'
 return {'direction':direction,'score':strength,'reason':'Momentum and moving average (not calibrated probability)','samples':len(values),'momentum_pct':round(mom,4),'volatility_pct':round(vol,4)}

def ts(v):
 if not v:return None
 if isinstance(v,(int,float)):return int(v)
 try:return int(datetime.fromisoformat(v.replace('Z','+00:00')).timestamp())
 except (ValueError,AttributeError):return None

def cents(m,side):
 # Prefer native dollar-string fields. Legacy cent fields only as fallback.
 for key in (side+'_ask_dollars',side+'_ask'):
  v=m.get(key)
  if v is None or v=='':continue
  try:
   n=Decimal(str(v));n=float(n*100 if key.endswith('_dollars') else n)
   if math.isfinite(n) and 0<=n<=100:return round(n,2)
  except (InvalidOperation,ValueError):continue
 return None

def discover(symbol,now):
 # Request official tickers; never construct from local clocks.
 result=get_json(KALSHI+'/markets',{'series_ticker':SERIES[symbol],'status':'open','limit':100})
 candidates=[]
 for m in result.get('markets',[]):
  close=ts(m.get('close_time')) or ts(m.get('expiration_time'))
  opened=ts(m.get('open_time'))
  if not close or not opened or not (opened<=now<close and 0<close-opened<=900):continue
  # Prelisted future markets must not be mistaken for currently active markets.
  if m.get('status') not in ('active','open') or m.get('result'):continue
  if not str(m.get('ticker','')).startswith(SERIES[symbol]+'-'):continue
  candidates.append((close,m))
 if not candidates:return None
 candidates.sort(key=lambda item:item[0]);close,m=candidates[0]
 return {'ticker':m['ticker'],'close_ts':close,'open_ts':ts(m.get('open_time')),
  'title':m.get('title'),'status':m.get('status'),'result':m.get('result'),
  'market_type':m.get('market_type'),'is_provisional':m.get('is_provisional',False),
  'yes_ask_cents':cents(m,'yes'),'no_ask_cents':cents(m,'no'),
  'yes_bid_cents':float(m['yes_bid_dollars'])*100 if m.get('yes_bid_dollars') else m.get('yes_bid'),
  'no_bid_cents':float(m['no_bid_dollars'])*100 if m.get('no_bid_dollars') else m.get('no_bid'),
  'target':m.get('floor_strike'),'strike_type':m.get('strike_type'),
  'rules':m.get('rules_primary'),'rules_secondary':m.get('rules_secondary'),
  'updated_at':int(time.time()),'source':'Kalshi public API','rules_note':'Use official market rules and CF Benchmarks settlement, not Coinbase spot.'}

def settle(c,now):
 # Keep historical models intact; new unified calls have their own records.
 cache={}
 for table in ('contract_calls','predictions'):
  pending=c.execute("SELECT * FROM "+table+" WHERE status='pending' AND close_ts<=? ORDER BY close_ts LIMIT 25",(now,)).fetchall()
  for p in pending:
   try:
    if p['ticker'] not in cache:
     cache[p['ticker']]=get_json(KALSHI+'/markets/'+urllib.parse.quote(p['ticker'],safe='')).get('market',{})
    market=cache[p['ticker']];result=str(market.get('result') or '').lower()
    if market.get('ticker')!=p['ticker']:raise ValueError('Settlement ticker mismatch')
    if market.get('status') not in ('finalized','settled') or market.get('is_provisional') or result not in ('yes','no'):continue
    outcome='UP' if result=='yes' else 'DOWN'
    if table=='contract_calls':
     evidence=json.dumps({k:market.get(k) for k in ('ticker','status','result','is_provisional','settlement_ts','settlement_value_dollars')})
     c.execute("UPDATE contract_calls SET status='verified',result=?,verified_at=?,settlement_evidence=? WHERE ticker=? AND status='pending'",(outcome,now,evidence,p['ticker']))
    else:
     c.execute("UPDATE predictions SET status='verified',result=?,verified_at=? WHERE ticker=? AND status='pending'",(outcome,now,p['ticker']))
   except Exception as e:log.warning('Settlement lookup %s: %s',p['ticker'],e)

def collect_symbol(symbol):
 now=int(time.time())
 with LOCK:previous=dict(STATE.get(symbol,{}))
 state={'updated':now,'market':previous.get('market'),'market_error':None,'error':None,
        'price':previous.get('price'),'price_updated':previous.get('price_updated')}
 try:
  price=coinbase(symbol);sampled=int(time.time())
  state.update(price=price,price_updated=sampled)
  with db() as c:
   c.execute('INSERT OR REPLACE INTO samples VALUES(?,?,?)',(symbol,sampled,price))
   c.execute('DELETE FROM samples WHERE symbol=? AND ts<?',(symbol,now-7*86400))
   rows=list(reversed(c.execute('SELECT ts,price FROM samples WHERE symbol=? ORDER BY ts DESC LIMIT 120',(symbol,)).fetchall()))
   # A restart or network gap cannot masquerade as continuous recent momentum.
   recent=[]
   for row in rows:
    if recent and row['ts']-recent[-1]['ts']>FRESH:recent=[]
    recent.append(row)
   state['momentum']=indicators([r['price'] for r in recent])
 except Exception as e:
  state['error']=str(e);state['momentum']=indicators([]);log.warning('Coinbase %s: %s',symbol,e)
 try:state['market']=discover(symbol,int(time.time()))
 except Exception as e:state['market_error']=str(e);log.warning('Kalshi %s: %s',symbol,e)
 now=int(time.time())
 with LOCK:cloud=dict(ICHIMOKU_STATE.get(symbol,{}))
 signal=evaluate(symbol,state,cloud,now)
 if signal['direction'] in ('UP','DOWN'):
  market=state['market']
  evidence_cloud={k:v for k,v in cloud.items() if k != '_candles'}
  evidence=json.dumps({'market':market,'momentum':state['momentum'],'ichimoku':evidence_cloud,
   'checks':signal['checks'],'recorded_at':now},allow_nan=False)
  with db() as c:
   c.execute('''INSERT OR IGNORE INTO contract_calls
    (ticker,symbol,created,lock_deadline,close_ts,direction,score,model_version,reference_price,evidence)
    VALUES(?,?,?,?,?,?,?,?,?,?)''',
    (market['ticker'],symbol,now,market['close_ts']-30,market['close_ts'],signal['direction'],
     state['momentum']['score'],ichimoku.MODEL,state['price'],evidence))
 with LOCK:STATE[symbol]=state


def cycle():
 with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(collect_symbol,PRODUCTS))
 try:
  with db() as c:settle(c,int(time.time()))
 except Exception as e:log.warning('Settlement cycle: %s',e)


def snapshot():
 now=int(time.time());payload={'now':now,'started':STARTED,'model_version':ichimoku.MODEL,
  'poll_seconds':POLL,'fresh_seconds':FRESH,'symbols':{}}
 with LOCK:
  states={k:dict(v) for k,v in STATE.items()}
  clouds={k:dict(v) for k,v in ICHIMOKU_STATE.items()}
 with db() as c:
  for sym in PRODUCTS:
   state=states.get(sym,{'error':'Waiting for first update'})
   cloud=clouds.get(sym,{})
   signal=evaluate(sym,state,cloud,now)
   market=state.get('market') or {}
   current=c.execute('SELECT * FROM contract_calls WHERE ticker=? AND symbol=? AND model_version=?',
    (market.get('ticker'),sym,ichimoku.MODEL)).fetchone()
   if current and (signal.get('ticker')!=current['ticker'] or current['close_ts']!=market.get('close_ts') or
    not market.get('open_ts',now+1)<=current['created']<=now or
    current['created']>=current['lock_deadline'] or current['status']!='pending'):
    current=None
   # A saved forecast is immutable. Never issue a reversal for the same ticker,
   # or expose a legacy/expired call as this round's current call.
   if signal['direction'] in ('UP','DOWN'):
    if not current:
     signal.update(direction='WAIT',reason='Checks pass; waiting for collector to lock this contract')
    elif current['direction']!=signal['direction']:
     signal.update(direction='WAIT',reason='Conditions conflict with the saved call; no second call for this contract')
   live=signal.get('ticker') and signal.get('close_ts',0)>now
   current=dict(current) if current and live else None
   history=c.execute('SELECT ts,price FROM samples WHERE symbol=? AND ts>=? ORDER BY ts',(sym,now-3600)).fetchall()
   calls=c.execute('SELECT * FROM contract_calls WHERE symbol=? ORDER BY created DESC LIMIT 200',(sym,)).fetchall()
   legacy=c.execute('SELECT * FROM predictions WHERE symbol=? ORDER BY created DESC LIMIT 200',(sym,)).fetchall()
   stats=c.execute('''SELECT model_version,COUNT(*) AS total,
    SUM(CASE WHEN status='verified' THEN 1 ELSE 0 END) AS verified,
    SUM(CASE WHEN status='verified' AND direction=result THEN 1 ELSE 0 END) AS wins
    FROM contract_calls WHERE symbol=? GROUP BY model_version''',(sym,)).fetchall()
   public_cloud={k:v for k,v in cloud.items() if k != '_candles'}
   payload['symbols'][sym]={**state,'signal':signal,'current_call':current,
    'history':[dict(r) for r in history],'calls':[dict(r) for r in calls],
    'legacy_calls':[dict(r) for r in legacy],'stats':[dict(r) for r in stats],
    'ichimoku':public_cloud}
 payload['phone_alerts']=telegram_alerts.public_status(db)
 return payload

def collector():
 while True:
  started=time.monotonic()
  try:cycle()
  except Exception:log.exception('Collector cycle failed')
  time.sleep(max(1,POLL-(time.monotonic()-started)))

class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(BASE),**kwargs)
 def send_json(self,payload):
  b=json.dumps(payload).encode();self.send_response(200)
  self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store')
  self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def do_GET(self):
  path=urllib.parse.urlsplit(self.path).path
  if path=='/health':return self.send_json({'ok':True,'uptime_seconds':int(time.time())-STARTED,'poll_seconds':POLL})
  if path=='/api/research':
   with db() as c:
    records=[dict(r) for r in c.execute('SELECT * FROM contract_calls ORDER BY created DESC').fetchall()]
   return self.send_json({'generated_at':int(time.time()),'report':research_report.build_report(records)})
  if path=='/api/state':
   return self.send_json(snapshot())
  if path in ('/','/index.html'):
   self.path='/index.html';return super().do_GET()
  if path=='/dashboard.js':return super().do_GET()
  self.send_error(404,'Not found')

if __name__=='__main__':
 logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
 init();threading.Thread(target=collector,daemon=True).start()
 threading.Thread(target=ichimoku_collector,daemon=True).start()
 threading.Thread(target=telegram_alerts.worker,args=(db,snapshot),daemon=True).start()
 port=int(os.getenv('PORT','8000'))
 print('MIRI AI Kalshi read-only backend listening on',port,flush=True)
 ThreadingHTTPServer(('0.0.0.0',port),Handler).serve_forever()
