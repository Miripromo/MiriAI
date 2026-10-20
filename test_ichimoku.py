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

    def test_confluence_requires_full_fresh_agreement(self):
        cloud=ic.analyze(ic.candles_from_response(bars(),NOW),NOW)
        self.assertEqual(ic.confluence({'direction':'UP'},cloud,NOW,NOW)['direction'],'UP')
        for momentum,i,now,spot,error in [({'direction':'DOWN'},cloud,NOW,NOW,None),({'direction':'WAIT'},cloud,NOW,NOW,None),({'direction':'UP'},{**cloud,'error':'outage'},NOW,NOW,None),({'direction':'UP'},cloud,NOW+151,NOW+151,None),({'direction':'UP'},cloud,NOW,NOW-46,None),({'direction':'UP'},cloud,NOW,NOW,'outage')]:
            self.assertEqual(ic.confluence(momentum,i,now,spot,error)['direction'],'WAIT')


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.old=s.DB;s.DB=Path(__file__).parent/(str(uuid.uuid4())+'.db')
        s.STATE.clear();s.ICHIMOKU_STATE.clear();s.init()
    def tearDown(self):
        for suffix in ('','-wal','-shm'):Path(str(s.DB)+suffix).unlink(missing_ok=True)
        s.DB=self.old
    def seed(self,now):
        with s.db() as c:c.executemany('INSERT INTO samples VALUES(?,?,?)',[('BTC',now-(12-i)*s.POLL,100*1.001**i) for i in range(12)])
    def collect(self,now):
        market={'ticker':'TEST','close_ts':now+300,'updated_at':now}
        with patch.object(s.time,'time',return_value=now),patch.object(s,'coinbase',return_value=102),patch.object(s,'discover',return_value=market):s.collect_symbol('BTC')
    def test_original_call_unchanged_assessment_frozen_once(self):
        now=NOW;self.seed(now)
        s.ICHIMOKU_STATE['BTC']=ic.analyze(ic.candles_from_response(bars(),now),now)
        self.collect(now)
        with s.db() as c:
            original=dict(c.execute('SELECT * FROM predictions').fetchone());a=dict(c.execute('SELECT * FROM ichimoku_assessments').fetchone())
        self.assertEqual(original['model_version'],'momentum-v1');self.assertEqual(original['score'],100)
        self.assertEqual(a['direction'],'UP');self.assertEqual(a['created'],original['created'])
        s.ICHIMOKU_STATE['BTC']={'error':'later outage'};self.collect(now+10)
        with s.db() as c:
            self.assertEqual(dict(c.execute('SELECT * FROM predictions').fetchone()),original)
            self.assertEqual(dict(c.execute('SELECT * FROM ichimoku_assessments').fetchone()),a)
    def test_outage_abstains_without_blocking_baseline(self):
        self.seed(NOW);s.ICHIMOKU_STATE['BTC']={'error':'candles offline'};self.collect(NOW)
        with s.db() as c:
            self.assertEqual(c.execute('SELECT direction FROM predictions').fetchone()[0],'UP')
            self.assertEqual(c.execute('SELECT direction FROM ichimoku_assessments').fetchone()[0],'WAIT')
    def test_failed_optional_record_does_not_erase_baseline(self):
        self.seed(NOW)
        with patch.object(s,'record_ichimoku_assessment',side_effect=OSError('test')):self.collect(NOW)
        with s.db() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM predictions').fetchone()[0],1)
    def test_no_historical_backfill(self):
        self.seed(NOW)
        with s.db() as c:c.execute("INSERT INTO predictions(ticker,symbol,created,lock_deadline,close_ts,direction,score,model_version) VALUES('TEST','BTC',1,2,3,'DOWN',30,'momentum-v1')")
        self.collect(NOW)
        with s.db() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM ichimoku_assessments').fetchone()[0],0)
    def test_collector_request_and_failure(self):
        with patch.object(s.time,'time',return_value=NOW),patch.object(s,'get_json',return_value=bars()[::-1]) as request:s.collect_ichimoku('BTC')
        self.assertTrue(s.ICHIMOKU_STATE['BTC']['ready'])
        self.assertEqual(request.call_args.args[1]['granularity'],60)
        with patch.object(s,'get_json',side_effect=OSError('offline')):s.collect_ichimoku('BTC')
        self.assertIn('offline',s.ICHIMOKU_STATE['BTC']['error'])
    def test_forward_stats_use_only_official_verified_results(self):
        self.seed(NOW);s.ICHIMOKU_STATE['BTC']=ic.analyze(ic.candles_from_response(bars(),NOW),NOW);self.collect(NOW)
        a=s.snapshot()['symbols']['BTC']['ichimoku_comparison'];self.assertEqual(a['confirmed'],1);self.assertEqual(a['verified_confirmed'],0)
        with patch.object(s,'get_json',return_value={'market':{'status':'finalized','result':'yes'}}):
            with s.db() as c:s.settle(c,NOW+400)
        a=s.snapshot()['symbols']['BTC']['ichimoku_comparison'];self.assertEqual(a['correct_confirmed'],1);self.assertEqual(a['baseline_correct'],1)


if __name__=='__main__':unittest.main()
