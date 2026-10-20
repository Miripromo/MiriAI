import json
import math
from pathlib import Path
import random
import unittest
import uuid
from unittest.mock import patch
import ichimoku as ic
import server as s

NOW=20000//60*60+5


def bars(count=78,kind='up',now=NOW):
    start=now//60*60-count*60
    raw=[]
    for j in range(count):
        low,high,opened,close=98+j,102+j,100+j,101+j
        if kind=='down':low,high,opened,close=400-high,400-low,400-opened,400-close
        if kind=='flat':low,high,opened,close=99,101,100,100
        raw.append([start+j*60,low,high,opened,close,10])
    return raw


class CalculationTests(unittest.TestCase):
    def test_exact_midpoints_and_displacement(self):
        a=ic.analyze(ic.candles_from_response(bars(),NOW),NOW)
        self.assertEqual(a['tenkan'],173)
        self.assertEqual(a['kijun'],164.5)
        self.assertEqual(a['cloud_a'],142.75)
        self.assertEqual(a['cloud_b'],125.5)
        self.assertEqual(a['projected_a'],168.75)
        self.assertEqual(a['projected_b'],151.5)
        self.assertNotEqual(a['cloud_a'],a['projected_a'])
        self.assertEqual(a['direction'],'UP')
        self.assertEqual(a['chikou'],'bullish')
        self.assertEqual(a['tk_cross'],'none')

    def test_down_and_flat(self):
        for kind,expected in [('down','DOWN'),('flat','WAIT')]:
            self.assertEqual(ic.analyze(ic.candles_from_response(bars(kind=kind),NOW),NOW)['direction'],expected)

    def test_cross_is_separate_from_alignment_and_chikou_must_clear_range(self):
        raw=bars(kind='flat')
        for row in raw[-9:]:row[1:5]=[100,102,101,101]
        result=ic.analyze(ic.candles_from_response(raw,NOW),NOW)
        self.assertEqual(result['tk_cross'],'bullish')
        self.assertEqual(result['direction'],'WAIT')  # flat historical cloud
        raw=bars();raw[-27][2]=raw[-1][4]
        result=ic.analyze(ic.candles_from_response(raw,NOW),NOW)
        self.assertEqual(result['chikou'],'blocked')
        self.assertEqual(result['direction'],'WAIT')

    def test_78_bar_warmup_and_gaps(self):
        for count in (0,26,52,77):
            self.assertFalse(ic.analyze(ic.candles_from_response(bars(count),NOW),NOW)['ready'])
        raw=bars();del raw[-10]
        result=ic.analyze(ic.candles_from_response(raw,NOW),NOW)
        self.assertFalse(result['ready'])
        raw=bars(100);del raw[0]
        self.assertTrue(ic.analyze(ic.candles_from_response(raw,NOW),NOW)['ready'])
        raw=bars(100);del raw[-10]
        self.assertIn('Gap',ic.analyze(ic.candles_from_response(raw,NOW),NOW)['reason'])

    def test_partial_future_bars_and_two_second_guard(self):
        raw=bars();normalized=ic.candles_from_response(raw,NOW)
        current=NOW//60*60
        raw.extend([[current,1,999999,100,500,10],[current+60,1,9999999,100,600,10]])
        self.assertEqual(ic.candles_from_response(raw,NOW),normalized)
        exact_end=NOW//60*60
        self.assertEqual(len(ic.candles_from_response(bars(now=exact_end),exact_end)),77)
        self.assertEqual(len(ic.candles_from_response(bars(now=exact_end),exact_end+2)),78)

    def test_sort_duplicates_and_invalid_data(self):
        raw=bars();self.assertEqual(ic.candles_from_response(raw[::-1]+[raw[0]],NOW),ic.candles_from_response(raw,NOW))
        for bad in ({},[[1]],[[120,math.nan,100,99,100,1]],[[120,101,100,100,100,1]],[[121,98,102,100,101,1]]):
            with self.subTest(bad=bad),self.assertRaises((ValueError,TypeError)):ic.candles_from_response(bad,NOW)
        conflict=raw[0].copy();conflict[4]+=.5
        with self.assertRaisesRegex(ValueError,'Conflicting'):ic.candles_from_response(raw+[conflict],NOW)

    def test_stale_and_future_bar_rejected(self):
        normalized=ic.candles_from_response(bars(),NOW)
        self.assertFalse(ic.analyze(normalized,NOW+151)['ready'])
        self.assertFalse(ic.analyze(normalized,NOW-100)['ready'])

    def test_no_lookahead_when_later_data_arrives(self):
        raw=bars(100);past_now=raw[80][0]+5
        before=ic.analyze(ic.candles_from_response(raw[:80],past_now),past_now)
        after=ic.analyze(ic.candles_from_response(raw,past_now),past_now)
        self.assertEqual(before,after)

    def test_random_data_against_independent_reference(self):
        rng=random.Random(4)
        for _ in range(30):
            raw=bars(120)
            for row in raw:
                center=rng.uniform(80,150);row[1:5]=[center-3,center+4,center,center+1]
            a=ic.analyze(ic.candles_from_response(raw,NOW),NOW)
            def mid(window):return (max(r[2] for r in window)+min(r[1] for r in window))/2
            self.assertEqual(a['tenkan'],mid(raw[-9:]))
            self.assertEqual(a['kijun'],mid(raw[-26:]))
            self.assertEqual(a['cloud_a'],(mid(raw[-35:-26])+mid(raw[-52:-26]))/2)
            self.assertEqual(a['cloud_b'],mid(raw[-78:-26]))

def market(now=NOW,ticker='KXBTC15M-TEST'):
    return {'ticker':ticker,'open_ts':now-180,'close_ts':now+720,'updated_at':now,
            'status':'active','market_type':'binary','strike_type':'greater_or_equal',
            'target':160,'yes_ask_cents':45,'no_ask_cents':56,'result':''}


class ContractGateTests(unittest.TestCase):
    def decision(self,**changes):
        cloud=ic.analyze(ic.candles_from_response(bars(),NOW),NOW)
        args={'symbol':'BTC','series':'KXBTC15M','market':market(),
              'momentum':{'direction':'UP'},'cloud':cloud,'spot':178,
              'spot_updated':NOW,'now':NOW}
        args.update(changes);return ic.current_contract(**args)
    def test_requires_all_checks_and_current_ticker(self):
        d=self.decision();self.assertEqual(d['direction'],'UP');self.assertEqual(d['ticker'],'KXBTC15M-TEST')
        self.assertTrue(all(v['passed'] for v in d['checks']))
    def test_malformed_paused_future_expired_and_wrong_asset_markets(self):
        for change in [{'open_ts':NOW+10},{'open_ts':None},{'close_ts':NOW},
                       {'open_ts':NOW-1000},{'status':'closed'},{'status':'paused'},
                       {'ticker':'KXETH15M-TEST'},{'market_type':'scalar'},
                       {'strike_type':'between'},{'result':'yes'},{'is_provisional':True}]:
            with self.subTest(change=change):self.assertEqual(self.decision(market={**market(),**change})['direction'],'WAIT')
        self.assertEqual(self.decision(market=None)['direction'],'WAIT')
    def test_cutoff_and_two_current_round_candles(self):
        self.assertEqual(self.decision(market={**market(),'open_ts':NOW-60,'close_ts':NOW+840})['direction'],'WAIT')
        self.assertEqual(self.decision(market={**market(),'open_ts':NOW-870,'close_ts':NOW+30})['direction'],'WAIT')
    def test_stale_feed_disagreement_and_quote_fail_closed(self):
        cloud=ic.analyze(ic.candles_from_response(bars(),NOW),NOW)
        for change in [{'spot_updated':NOW-46},{'spot_updated':NOW+1},{'market_error':'outage'},
                       {'spot_error':'outage'},{'market':{**market(),'updated_at':NOW-46}},
                       {'cloud':{**cloud,'direction':'WAIT'}},
                       {'cloud':{**cloud,'error':'outage'}},{'cloud':{**cloud,'bar_end':NOW-151}},
                       {'market':{**market(),'yes_ask_cents':None}},
                       {'market':{**market(),'yes_ask_cents':100}}]:
            with self.subTest(change=change):self.assertEqual(self.decision(**change)['direction'],'WAIT')
    def test_live_cloud_and_target_must_still_agree(self):
        for spot in (float('nan'),150,160,100):self.assertEqual(self.decision(spot=spot)['direction'],'WAIT')
        for target in (None,178,200):self.assertEqual(self.decision(market={**market(),'target':target})['direction'],'WAIT')
    def test_momentum_no_longer_vetoes_confirmed_ichimoku(self):
        for momentum in ({'direction':'DOWN'},{'direction':'WAIT'},{}):
            self.assertEqual(self.decision(momentum=momentum)['direction'],'UP')
        cloud=ic.analyze(ic.candles_from_response(bars(kind='down'),NOW),NOW)
        self.assertEqual(self.decision(cloud=cloud,momentum={'direction':'UP'},spot=220,market={**market(),'target':250})['direction'],'DOWN')
    def test_live_guard_still_blocks_pullback_even_when_target_passes(self):
        decision=self.decision(spot=150,market={**market(),'target':140})
        self.assertEqual(decision['direction'],'WAIT')
        checks={v['label']:v['passed'] for v in decision['checks']}
        self.assertTrue(checks['Ichimoku trend confirmation']);self.assertTrue(checks['Contract target alignment'])
        self.assertFalse(checks['Live price still aligned'])
    def test_down_uses_no_quote_and_inverse_target_alignment(self):
        cloud=ic.analyze(ic.candles_from_response(bars(kind='down'),NOW),NOW)
        self.assertEqual(self.decision(cloud=cloud,momentum={'direction':'DOWN'},spot=220,market={**market(),'target':250})['direction'],'DOWN')


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.old=s.DB;s.DB=Path(__file__).parent/(str(uuid.uuid4())+'.db')
        s.STATE.clear();s.ICHIMOKU_STATE.clear();s.init()
    def tearDown(self):
        for suffix in ('','-wal','-shm'):Path(str(s.DB)+suffix).unlink(missing_ok=True)
        s.DB=self.old
    def seed(self,now):
        with s.db() as c:c.executemany('INSERT OR REPLACE INTO samples VALUES(?,?,?)',[('BTC',now-(12-i)*s.POLL,170*1.001**i) for i in range(12)])
    def collect(self,now=NOW,m=None,price=178):
        with patch.object(s.time,'time',return_value=now),patch.object(s,'coinbase',return_value=price),patch.object(s,'discover',return_value=m or market()):s.collect_symbol('BTC')
    def cloud(self,now=NOW):
        s.ICHIMOKU_STATE['BTC']=ic.analyze(ic.candles_from_response(bars(now=now),now),now)
    def snap(self,now=NOW):
        with patch.object(s.time,'time',return_value=now):return s.snapshot()['symbols']['BTC']
    def test_one_unified_call_no_momentum_only_call(self):
        self.seed(NOW);self.cloud();self.collect()
        with s.db() as c:
            call=dict(c.execute('SELECT * FROM contract_calls').fetchone())
            self.assertEqual(c.execute('SELECT COUNT(*) FROM predictions').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM ichimoku_assessments').fetchone()[0],0)
        self.assertEqual(call['model_version'],ic.MODEL)
        self.assertTrue(all(v['passed'] for v in json.loads(call['evidence'])['checks']))
        self.assertEqual(self.snap()['signal']['direction'],'UP')
        self.collect(NOW+10)
        with s.db() as c:self.assertEqual(dict(c.execute('SELECT * FROM contract_calls').fetchone()),call)
    def test_ichimoku_outage_prevents_any_call(self):
        self.seed(NOW);s.ICHIMOKU_STATE['BTC']={'error':'offline'};self.collect()
        with s.db() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM contract_calls').fetchone()[0],0)
        self.assertEqual(self.snap()['signal']['direction'],'WAIT')
    def test_closed_and_next_round_never_reuse_old_call(self):
        self.seed(NOW);self.cloud();self.collect()
        self.assertIsNone(self.snap(NOW+721)['current_call'])
        self.assertEqual(self.snap(NOW+721)['signal']['direction'],'WAIT')
        with s.LOCK:s.STATE['BTC']['market']=market(NOW+900,'KXBTC15M-NEXT')
        self.assertIsNone(self.snap()['current_call']);self.assertEqual(self.snap()['signal']['direction'],'WAIT')
    def test_legacy_current_ticker_cannot_bypass_combined_checks(self):
        with s.db() as c:c.execute("INSERT INTO predictions(ticker,symbol,created,lock_deadline,close_ts,direction,score,model_version) VALUES('KXBTC15M-TEST','BTC',1,2,3,'UP',100,'momentum-v1')")
        self.seed(NOW);self.collect()
        self.assertIsNone(self.snap()['current_call']);self.assertEqual(self.snap()['signal']['direction'],'WAIT')
        self.cloud();self.collect(NOW+10)
        self.assertEqual(self.snap(NOW+10)['current_call']['model_version'],ic.MODEL)
        with s.db() as c:self.assertEqual(c.execute('SELECT model_version FROM predictions').fetchone()[0],'momentum-v1')
    def test_snapshot_never_emits_unsaved_or_reverse_call(self):
        self.seed(NOW);self.cloud();self.collect()
        with s.db() as c:c.execute("UPDATE contract_calls SET direction='DOWN'")
        self.assertEqual(self.snap()['signal']['direction'],'WAIT')
        with s.db() as c:c.execute('DELETE FROM contract_calls')
        self.assertEqual(self.snap()['signal']['direction'],'WAIT')
    def test_previous_model_current_call_is_not_rewritten_or_replayed(self):
        self.seed(NOW);self.cloud();self.collect()
        with s.db() as c:c.execute("UPDATE contract_calls SET model_version='miri-current-confluence-v1'")
        self.collect(NOW+10)
        snap=self.snap(NOW+10)
        self.assertEqual(snap['signal']['direction'],'WAIT');self.assertIn('next contract',snap['signal']['reason'])
        self.assertIsNone(snap['current_call'])
        with s.db() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM contract_calls').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT model_version FROM contract_calls').fetchone()[0],'miri-current-confluence-v1')
    def test_ichimoku_can_issue_call_without_momentum_warmup(self):
        self.cloud();self.collect()
        snap=self.snap()
        self.assertEqual(snap['momentum']['direction'],'WAIT')
        self.assertEqual(snap['signal']['direction'],'UP')
        self.assertEqual(snap['current_call']['model_version'],ic.MODEL)
    def test_cutoff_stale_quotes_and_target_conflict_prevent_records(self):
        for bad in [{**market(),'close_ts':NOW+30,'open_ts':NOW-870},
                    {**market(),'updated_at':NOW-46},{**market(),'target':200},
                    {**market(),'open_ts':NOW+1}]:
            self.seed(NOW);self.cloud();self.collect(m=bad)
        with s.db() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM contract_calls').fetchone()[0],0)
    def test_collector_request_and_failure(self):
        with patch.object(s.time,'time',return_value=NOW),patch.object(s,'get_json',return_value=bars()[::-1]) as request:s.collect_ichimoku('BTC')
        self.assertTrue(s.ICHIMOKU_STATE['BTC']['ready']);self.assertEqual(request.call_args.args[1]['granularity'],60)
        with patch.object(s,'get_json',side_effect=OSError('offline')):s.collect_ichimoku('BTC')
        self.assertIn('offline',s.ICHIMOKU_STATE['BTC']['error'])
    def test_discovery_excludes_prelisted_and_bad_status(self):
        raw=[{**market(),'ticker':'KXBTC15M-FUTURE','open_time':NOW+10,'close_time':NOW+910},
             {**market(),'ticker':'KXBTC15M-PAUSED','status':'paused','open_time':NOW-180,'close_time':NOW+720},
             {**market(),'open_time':NOW-180,'close_time':NOW+720}]
        with patch.object(s,'get_json',return_value={'markets':raw}):self.assertEqual(s.discover('BTC',NOW)['ticker'],'KXBTC15M-TEST')
    def test_only_matching_final_official_results_score_unified_model(self):
        self.seed(NOW);self.cloud();self.collect()
        for response in [{'ticker':'KXBTC15M-TEST','status':'closed','result':'yes'},
                         {'ticker':'KXBTC15M-WRONG','status':'finalized','result':'yes'},
                         {'ticker':'KXBTC15M-TEST','status':'finalized','result':'yes','is_provisional':True}]:
            with patch.object(s,'get_json',return_value={'market':response}):
                with s.db() as c:s.settle(c,NOW+800)
            self.assertEqual(self.snap(NOW+800)['stats'][0]['verified'],0)
        with patch.object(s,'get_json',return_value={'market':{'ticker':'KXBTC15M-TEST','status':'finalized','result':'yes'}}):
            with s.db() as c:s.settle(c,NOW+800)
        self.assertEqual(self.snap(NOW+800)['stats'][0]['wins'],1)
        with s.db() as c:self.assertIn('finalized',c.execute('SELECT settlement_evidence FROM contract_calls').fetchone()[0])


if __name__=='__main__':unittest.main()
