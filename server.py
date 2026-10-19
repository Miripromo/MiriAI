"""MIRI AI read-only Kalshi market monitor. Python standard library only."""
import json, os, sqlite3, threading, time, urllib.request, urllib.parse, logging
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

BASE=Path(__file__).resolve().parent
DATA=Path(os.getenv('DATA_DIR',str(BASE))); DATA.mkdir(parents=True,exist_ok=True)
DB=DATA/'miri.db'
PRODUCTS={'BTC':'BTC-USD','ETH':'ETH-USD'}
SERIES={'BTC':'KXBTC15M','ETH':'KXETH15M'}
KALSHI=os.getenv('KALSHI_API_BASE','https://api.elections.kalshi.com/trade-api/v2').rstrip('/')
STATE={}; LOCK=threading.Lock(); log=logging.getLogger('miri')
POLL=int(os.getenv('POLL_SECONDS','10'))

def db():
 c=sqlite3.connect(DB,timeout=20);c.row_factory=sqlite3.Row;c.execute('PRAGMA busy_timeout=20000');return c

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

def get_json(url,params=None):
 if params:url+='?'+urllib.parse.urlencode(params)
 req=urllib.request.Request(url,headers={'User-Agent':'MiriAI-Research/1.0','Accept':'application/json'})
 with urllib.request.urlopen(req,timeout=10) as resp:return json.load(resp)

def coinbase(symbol):
 x=get_json('https://api.exchange.coinbase.com/products/'+PRODUCTS[symbol]+'/ticker')
 return float(x['price'])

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
   n=Decimal(str(v));return round(float(n*100 if key.endswith('_dollars') else n),2)
  except (InvalidOperation,ValueError):continue
 return None

def discover(symbol,now):
 # Request official tickers; never construct from local clocks.
 result=get_json(KALSHI+'/markets',{'series_ticker':SERIES[symbol],'status':'open','limit':100})
 candidates=[]
 for m in result.get('markets',[]):
  close=ts(m.get('close_time')) or ts(m.get('expiration_time'))
  opened=ts(m.get('open_time'))
  if not close or not (now<close<=now+3600):continue
  # Prelisted future markets must not be mistaken for currently active markets.
  if opened and opened>now:continue
  candidates.append((close,m))
 if not candidates:return None
 candidates.sort(key=lambda item:item[0]);close,m=candidates[0]
 return {'ticker':m['ticker'],'close_ts':close,'open_ts':ts(m.get('open_time')),
  'title':m.get('title'),'status':m.get('status'),'result':m.get('result'),
  'yes_ask_cents':cents(m,'yes'),'no_ask_cents':cents(m,'no'),
  'yes_bid_cents':float(m['yes_bid_dollars'])*100 if m.get('yes_bid_dollars') else m.get('yes_bid'),
  'no_bid_cents':float(m['no_bid_dollars'])*100 if m.get('no_bid_dollars') else m.get('no_bid'),
  'updated_at':now,'source':'Kalshi public API','rules_note':'Use official market rules and CF Benchmarks settlement, not Coinbase spot.'}

def settle(c,now):
 pending=c.execute("SELECT * FROM predictions WHERE status='pending' AND close_ts<=? ORDER BY close_ts LIMIT 25",(now,)).fetchall()
 for p in pending:
  try:
   market=get_json(KALSHI+'/markets/'+urllib.parse.quote(p['ticker'],safe='')).get('market',{})
   result=str(market.get('result') or '').lower()
   # Closed but not finalized is NOT a settled result.
   if market.get('status')!='settled' or result not in ('yes','no'):continue
   outcome='UP' if result=='yes' else 'DOWN'
   c.execute("UPDATE predictions SET status='verified',result=?,verified_at=? WHERE ticker=? AND status='pending'",(outcome,now,p['ticker']))
  except Exception as e:log.warning('Settlement lookup %s: %s',p['ticker'],e)

def cycle():
 now=int(time.time())
 for symbol in PRODUCTS:
  state={'updated':now,'market':None,'market_error':None,'error':None}
  try:
   price=coinbase(symbol);state['price']=price
   with db() as c:
    c.execute('INSERT OR REPLACE INTO samples VALUES(?,?,?)',(symbol,now,price))
    c.execute('DELETE FROM samples WHERE ts<?',(now-7*86400,))
    rows=c.execute('SELECT price FROM samples WHERE symbol=? ORDER BY ts DESC LIMIT 120',(symbol,)).fetchall()
    state['signal']=indicators([r['price'] for r in reversed(rows)])
  except Exception as e:state['error']=str(e);log.warning('Coinbase %s: %s',symbol,e)
  try:
   state['market']=discover(symbol,now)
   market=state['market'];signal=state.get('signal',{})
   if market and signal.get('direction') in ('UP','DOWN'):
    close=market['close_ts'];deadline=close-30
    # Lock only in the final 15-minute market interval, before 30-second cutoff.
    # The ticker uniquely identifies the contract and INSERT OR IGNORE preserves the first call.
    if close-900<=now<deadline:
     with db() as c:
      c.execute('''INSERT OR IGNORE INTO predictions
       (ticker,symbol,created,lock_deadline,close_ts,direction,score,model_version,reference_price)
       VALUES(?,?,?,?,?,?,?,?,?)''',
       (market['ticker'],symbol,now,deadline,close,signal['direction'],signal['score'],'momentum-v1',state.get('price')))
  except Exception as e:state['market_error']=str(e);log.warning('Kalshi %s: %s',symbol,e)
  with LOCK:STATE[symbol]=state
 try:
  with db() as c:settle(c,now)
 except Exception as e:log.warning('Settlement cycle: %s',e)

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
  if path=='/health':return self.send_json({'ok':True})
  if path=='/api/state':
   now=int(time.time());payload={'now':now,'symbols':{}}
   with LOCK:snapshot={k:dict(v) for k,v in STATE.items()}
   with db() as c:
    for sym in PRODUCTS:
     history=c.execute('SELECT ts,price FROM samples WHERE symbol=? ORDER BY ts DESC LIMIT 360',(sym,)).fetchall()
     calls=c.execute('SELECT * FROM predictions WHERE symbol=? ORDER BY created DESC LIMIT 50',(sym,)).fetchall()
     payload['symbols'][sym]={**snapshot.get(sym,{'error':'Waiting for first update'}),
      'history':[dict(r) for r in reversed(history)],'calls':[dict(r) for r in calls]}
   return self.send_json(payload)
  if path in ('/','/index.html'):
   self.path='/index.html';return super().do_GET()
  self.send_error(404,'Not found')

if __name__=='__main__':
 logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
 init();threading.Thread(target=collector,daemon=True).start()
 port=int(os.getenv('PORT','8000'))
 print('MIRI AI Kalshi read-only backend listening on',port,flush=True)
 ThreadingHTTPServer(('0.0.0.0',port),Handler).serve_forever()
