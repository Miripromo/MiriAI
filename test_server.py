"""Tests for the current unified read-only server (not retired momentum-only API)."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import server as s


class CurrentServerTests(unittest.TestCase):
    def setUp(self):
        self.old_db=s.DB
        self.temp=tempfile.TemporaryDirectory()
        s.DB=Path(self.temp.name)/'miri-test.db'
        s.STATE.clear();s.ICHIMOKU_STATE.clear();s.init()

    def tearDown(self):
        s.DB=self.old_db
        s.STATE.clear();s.ICHIMOKU_STATE.clear()
        self.temp.cleanup()

    def test_momentum_warmup_and_flat_abstain(self):
        self.assertEqual(s.indicators([100]*11)['direction'],'WAIT')
        self.assertEqual(s.indicators([100]*120)['direction'],'WAIT')

    def test_momentum_direction_is_symmetric(self):
        up=s.indicators([100*1.001**i for i in range(120)])
        down=s.indicators([100*.999**i for i in range(120)])
        self.assertEqual(up['direction'],'UP')
        self.assertEqual(down['direction'],'DOWN')

    def test_quotes_parse_dollar_and_cent_fields_safely(self):
        self.assertEqual(s.cents({'yes_ask_dollars':'0.42'},'yes'),42)
        self.assertEqual(s.cents({'yes_ask':37},'yes'),37)
        self.assertEqual(s.cents({'yes_ask_dollars':'NaN'},'yes'),None)
        self.assertEqual(s.cents({'yes_ask_dollars':'0'},'yes'),0)

    def test_discovery_uses_only_current_official_contract(self):
        payload={'markets':[
            {'ticker':'KXBTC15M-FUTURE','open_time':150,'close_time':300,'status':'active'},
            {'ticker':'KXBTC15M-CURRENT','open_time':50,'close_time':200,'status':'active',
             'market_type':'binary','strike_type':'greater_or_equal','floor_strike':100,
             'yes_ask_dollars':'0.51','no_ask_dollars':'0.49'}]}
        with patch.object(s,'get_json',return_value=payload):
            market=s.discover('BTC',100)
        self.assertEqual(market['ticker'],'KXBTC15M-CURRENT')
        self.assertEqual(market['target'],100)
        self.assertEqual(market['yes_ask_cents'],51)

    def _insert_contract(self,ticker='KXBTC15M-TEST'):
        with s.db() as c:
            c.execute('''INSERT INTO contract_calls
             (ticker,symbol,created,lock_deadline,close_ts,direction,score,model_version,reference_price,evidence)
             VALUES(?,?,?,?,?,?,?,?,?,?)''',
             (ticker,'BTC',1,70,100,'UP',50,'test-model',100,'{}'))

    def test_only_final_matching_official_settlement_is_verified(self):
        self._insert_contract()
        cases=[
            ({'ticker':'KXBTC15M-TEST','status':'closed','result':'yes'},'pending'),
            ({'ticker':'WRONG','status':'finalized','result':'yes'},'pending'),
            ({'ticker':'KXBTC15M-TEST','status':'finalized','result':'yes','is_provisional':True},'pending'),
            ({'ticker':'KXBTC15M-TEST','status':'finalized','result':'yes','is_provisional':False},'verified'),
        ]
        for market,expected in cases:
            with s.db() as c:c.execute("UPDATE contract_calls SET status='pending',result=NULL,verified_at=NULL")
            with patch.object(s,'get_json',return_value={'market':market}):
                with s.db() as c:s.settle(c,200)
            with s.db() as c:
                row=c.execute('SELECT status,result FROM contract_calls').fetchone()
            self.assertEqual(row['status'],expected)
            if expected=='verified':self.assertEqual(row['result'],'UP')

    def test_network_error_never_fabricates_settlement(self):
        self._insert_contract()
        with patch.object(s,'get_json',side_effect=OSError('network down')):
            with s.db() as c:s.settle(c,200)
        with s.db() as c:
            row=c.execute('SELECT status,result FROM contract_calls').fetchone()
        self.assertEqual(tuple(row),('pending',None))

    def test_legacy_predictions_survive_initialization(self):
        with s.db() as c:
            c.execute('''INSERT INTO predictions
             (ticker,symbol,created,lock_deadline,close_ts,direction,score,model_version)
             VALUES('OLD','BTC',1,70,100,'UP',50,'legacy-model')''')
        s.init()
        with s.db() as c:
            row=c.execute('SELECT model_version FROM predictions WHERE ticker="OLD"').fetchone()
        self.assertEqual(row['model_version'],'legacy-model')


if __name__=='__main__':
    unittest.main()
