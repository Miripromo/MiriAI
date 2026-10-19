import json
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
import server as s

class BackendTests(unittest.TestCase):
 def setUp(self):
  self.old=s.DB;s.DB=Path(__file__).parent/(str(uuid.uuid4())+'.db');s.STATE.clear();s.init()
 def tearDown(self):
  for suffix in ('','-wal','-shm'):Path(str(s.DB)+suffix).unlink(missing_ok=True)
  s.DB=self.old
 def prediction(self,ticker='T',close=100):
  with s.db() as c:c.execute('INSERT INTO predictions(ticker,symbol,created,lock_deadline,close_ts,direction,score,model_version) VALUES(?,?,?,?,?,?,?,?)',(ticker,'BTC',1,70,close,'UP',100,'momentum-v1'))
 def test_migration_preserves_legacy_prediction(self):
  self.prediction();s.init()
  with s.db() as c:self.assertEqual(c.execute('SELECT score,model_version FROM predictions').fetchone()[:],(100,'momentum-v1'))
 def test_warmup_and_flat_abstain(self):
  self.assertEqual(s.indicators([100]*11)['direction'],'WAIT');self.assertEqual(s.indicators([100]*120)['score'],0)
 def test_persistent_trend_does_not_clip(self):
  scores=[s.indicators([100*(1+r)**i for i in range(120)])['score'] for r in (.0001,.001,.01)]
  self.assertTrue(all(12<v<99.9 for v in scores),scores)
 def test_direction_symmetry(self):
  self.assertEqual(s.indicators([100*1.001**i for i in range(120)])['direction'],'UP')
  self.assertEqual(s.indicators([100*.999**i for i in range(120)])['direction'],'DOWN')
 def test_quotes_native_zero_and_invalid(self):
  self.assertEqual(s.cents({'yes_ask_dollars':'0'},'yes'),0)
  self.assertEqual(s.cents({'yes_ask_dollars':'.42','yes_ask':80},'yes'),42)
  self.assertIsNone(s.cents({'yes_ask_dollars':'NaN'},'yes'))
 def test_settlement_only_final_nonprovisional_matching_ticker(self):
  for status,result,provisional,ticker,expected in [('closed','yes',False,'T','pending'),('determined','yes',False,'T','pending'),('finalized','yes',True,'T','pending'),('finalized','scalar',False,'T','pending'),('finalized','no',False,'WRONG','pending'),('finalized','yes',False,'T','verified')]:
   with self.subTest(status=status,result=result,ticker=ticker,provisional=provisional):
    with s.db() as c:c.execute('DELETE FROM predictions');c.execute('DELETE FROM settlement_audit')
    self.prediction()
    with patch.object(s,'get_json',return_value={'market':{'ticker':ticker,'status':status,'result':result,'is_provisional':provisional}}):
     with s.db() as c:s.settle(c,200)
    with s.db() as c:
     self.assertEqual(c.execute('SELECT status FROM predictions').fetchone()[0],expected)
     self.assertEqual(c.execute('SELECT attempts FROM settlement_audit').fetchone()[0],1)
 def test_error_audited_no_fabricated_result(self):
  self.prediction()
  with patch.object(s,'get_json',side_effect=OSError('network down')):
   with s.db() as c:s.settle(c,200)
  with s.db() as c:
   self.assertEqual(c.execute('SELECT result FROM predictions').fetchone()[0],None)
   self.assertIn('network down',c.execute('SELECT error FROM settlement_audit').fetchone()[0])
 def test_pending_rotation_avoids_starvation(self):
  for i in range(30):self.prediction(str(i))
  with patch.object(s,'get_json',return_value={'market':{}}):
   with s.db() as c:s.settle(c,200);s.settle(c,201)
  with s.db() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM settlement_audit').fetchone()[0],30)
 def test_stale_coinbase_rejected(self):
  with patch.object(s,'get_json',return_value={'price':'100','time':'2020-01-01T00:00:00Z'}):
   with self.assertRaises(ValueError):s.coinbase('BTC')
 def test_discovery_excludes_future_market(self):
  with patch.object(s,'get_json',return_value={'markets':[{'ticker':'future','open_time':150,'close_time':300},{'ticker':'active','open_time':50,'close_time':200}]}):
   self.assertEqual(s.discover('BTC',100)['ticker'],'active')
 def test_outage_preserves_price_but_pauses_signal(self):
  s.STATE['BTC']={'price':100,'price_updated':1}
  with patch.object(s,'coinbase',side_effect=OSError('offline')),patch.object(s,'discover',side_effect=OSError('offline')):s.collect_symbol('BTC')
  self.assertEqual(s.STATE['BTC']['price'],100);self.assertEqual(s.STATE['BTC']['signal']['direction'],'WAIT')
  self.assertEqual(s.snapshot()['symbols']['BTC']['calls'],[])
 def test_record_once_with_model_version(self):
  now=int(time.time())
  with s.db() as c:
   c.executemany('INSERT INTO samples VALUES(?,?,?)',[('BTC',now-(12-i)*s.POLL,100*1.001**i) for i in range(12)])
  market={'ticker':'T','close_ts':now+300,'updated_at':now,'strike_type':'greater'}
  with patch.object(s,'coinbase',return_value=102),patch.object(s,'discover',return_value=market):s.collect_symbol('BTC');s.collect_symbol('BTC')
  with s.db() as c:
   rows=c.execute('SELECT * FROM predictions').fetchall();self.assertEqual(len(rows),1);self.assertEqual(rows[0]['model_version'],s.MODEL)

if __name__=='__main__':unittest.main()
