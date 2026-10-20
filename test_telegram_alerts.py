import copy
from io import BytesIO
import json
import os
from pathlib import Path
import unittest
import urllib.error
import uuid
from unittest.mock import patch
import ichimoku
import server as s
import telegram_alerts as ta
import telegram_setup
from test_ichimoku import NOW, bars, market

CONFIG={'enabled':True,'configured':True,'token':'12345:'+'x'*30,
        'chat_id':'123456','recipient_key':'test-recipient-fingerprint'}


def payload():
    cloud=ichimoku.analyze(ichimoku.candles_from_response(bars(),NOW),NOW)
    m=market();momentum={'direction':'UP'}
    signal=ichimoku.current_contract('BTC','KXBTC15M',m,momentum,cloud,178,NOW,NOW)
    call={'ticker':m['ticker'],'symbol':'BTC','created':NOW,'close_ts':m['close_ts'],
          'direction':'UP','model_version':ichimoku.MODEL,'status':'pending'}
    x={'signal':signal,'current_call':call,'market':m,'ichimoku':cloud,'price_updated':NOW}
    return {'now':NOW,'fresh_seconds':45,'model_version':ichimoku.MODEL,'symbols':{'BTC':x}}


class AlertTests(unittest.TestCase):
    def setUp(self):
        self.old=s.DB;s.DB=Path(__file__).parent/(str(uuid.uuid4())+'.db');s.init()
    def tearDown(self):
        for suffix in ('','-wal','-shm'):Path(str(s.DB)+suffix).unlink(missing_ok=True)
        s.DB=self.old
    def run_alerts(self,data=None,sender=None,now=NOW,config=None):
        data=payload() if data is None else data
        ta.dispatch(s.db,lambda:copy.deepcopy(data),config=CONFIG if config is None else config,
                    clock=lambda:now,sender=sender or (lambda config,text:{'status':'sent','message_id':42}))
    def row(self):
        with s.db() as c:return dict(c.execute('SELECT * FROM telegram_alerts').fetchone())
    def test_confirmed_call_sent_once_across_reinitialization_and_wait(self):
        sent=[];sender=lambda c,text:(sent.append(text) or {'status':'sent','message_id':42})
        self.run_alerts(sender=sender);s.init();self.run_alerts(sender=sender)
        wait=payload();wait['symbols']['BTC']['signal']['direction']='WAIT';self.run_alerts(data=wait,sender=sender)
        self.run_alerts(sender=sender)
        self.assertEqual(len(sent),1);self.assertEqual(self.row()['status'],'sent')
        self.assertIn('KXBTC15M-TEST',sent[0]);self.assertIn('YES / UP',sent[0]);self.assertIn('Contract ends:',sent[0]);self.assertIn('Not a guaranteed win',sent[0])
        self.assertNotIn(CONFIG['token'],sent[0]);self.assertNotIn(CONFIG['chat_id'],sent[0])
    def test_disabled_or_incomplete_config_never_sends(self):
        for config in [{**CONFIG,'enabled':False},{**CONFIG,'configured':False}]:
            self.run_alerts(config=config,sender=lambda *args:self.fail('Unexpected send'))
        with s.db() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM telegram_alerts').fetchone()[0],0)
    def test_eth_down_alert_works_without_a_btc_call(self):
        d=payload();x=d['symbols'].pop('BTC');d['symbols']['ETH']=x
        for obj in (x['signal'],x['current_call'],x['market']):obj['ticker']='KXETH15M-TEST'
        x['current_call']['direction']=x['signal']['direction']='DOWN'
        sent=[]
        self.run_alerts(data=d,sender=lambda config,text:(sent.append(text) or {'status':'sent','message_id':7}))
        self.assertEqual(len(sent),1);self.assertIn('ETH · NO / DOWN',sent[0]);self.assertIn('asset=ETH',sent[0])
    def test_wait_stale_expired_legacy_wrong_ticker_and_old_call_never_send(self):
        def reject(data):
            self.run_alerts(data=data,sender=lambda *args:self.fail('Unexpected send'))
        for field,value in [('direction','WAIT'),('ticker','KXBTC15M-WRONG'),('close_ts',NOW+300)]:
            d=payload();d['symbols']['BTC']['signal'][field]=value;reject(d)
        for field,value in [('model_version','momentum-v1'),('created',NOW-61),('status','verified')]:
            d=payload();d['symbols']['BTC']['current_call'][field]=value;reject(d)
        for change in [{'price_updated':NOW-46},{'error':'outage'},{'market_error':'outage'}]:
            d=payload();d['symbols']['BTC'].update(change);reject(d)
        d=payload();d['symbols']['BTC']['ichimoku']['bar_end']=NOW-151;reject(d)
        d=payload();d['symbols']['BTC']['signal']['checks'][0]['passed']=False;reject(d)
        d=payload();d['symbols']['BTC']['market']['close_ts']=NOW;reject(d)
        d=payload();d['now']=NOW-11;reject(d)
    def test_cutoff_and_future_open_never_send(self):
        for opened,closed in [(NOW+1,NOW+900),(NOW-870,NOW+30)]:
            d=payload();x=d['symbols']['BTC'];x['market'].update(open_ts=opened,close_ts=closed)
            x['signal']['close_ts']=closed;x['current_call']['close_ts']=closed
            self.run_alerts(data=d,sender=lambda *args:self.fail('Unexpected send'))
    def test_rechecks_conditions_before_actual_delivery(self):
        good=payload();bad=payload();bad['symbols']['BTC']['signal']['direction']='WAIT'
        seq=iter([good,bad,bad])
        ta.dispatch(s.db,lambda:next(seq),config=CONFIG,clock=lambda:NOW,sender=lambda *args:self.fail('Unexpected send'))
        self.assertEqual(self.row()['status'],'skipped')
    def test_uncertain_delivery_is_not_retried(self):
        attempts=[]
        def uncertain(*args):attempts.append(1);raise TimeoutError('https://api.telegram.org/bot'+CONFIG['token'])
        with self.assertLogs('miri.alerts',level='WARNING') as captured:self.run_alerts(sender=uncertain)
        self.assertNotIn(CONFIG['token'],' '.join(captured.output))
        self.run_alerts(sender=uncertain)
        self.assertEqual(len(attempts),1);self.assertEqual(self.row()['status'],'unknown')
    def test_crash_reservation_is_not_resent(self):
        with s.db() as c:c.execute("INSERT INTO telegram_alerts(ticker,model_version,recipient_key,status,attempts,attempted_at) VALUES(?,?,?,'sending',1,?)",('KXBTC15M-TEST',ichimoku.MODEL,CONFIG['recipient_key'],NOW))
        self.run_alerts(sender=lambda *args:self.fail('Unexpected resend'))
    def test_rate_limit_retry_is_bounded_and_requires_still_fresh_call(self):
        sends=[]
        def limited(*args):sends.append(1);return {'status':'retry','retry_after':5,'error_code':'rate_limited'}
        self.run_alerts(sender=limited);self.run_alerts(sender=limited,now=NOW+1)
        self.assertEqual(len(sends),1)
        self.run_alerts(sender=limited,now=NOW+5);self.run_alerts(sender=limited,now=NOW+10);self.run_alerts(sender=limited,now=NOW+15)
        self.assertEqual(len(sends),3);self.assertEqual(self.row()['attempts'],3)
        self.run_alerts(sender=lambda *args:self.fail('Old call replayed'),now=NOW+61)
    def test_settings_only_accepts_explicit_opt_in_and_private_numeric_chat(self):
        with patch.dict(os.environ,{'TELEGRAM_BOT_TOKEN':CONFIG['token'],'TELEGRAM_CHAT_ID':CONFIG['chat_id'],'TELEGRAM_ALERTS_ENABLED':'true'}):
            self.assertTrue(ta.settings()['configured']);self.assertTrue(ta.settings()['enabled'])
        with patch.dict(os.environ,{'TELEGRAM_BOT_TOKEN':CONFIG['token'],'TELEGRAM_CHAT_ID':'-123','TELEGRAM_ALERTS_ENABLED':'false'}):
            self.assertFalse(ta.settings()['configured']);self.assertFalse(ta.settings()['enabled'])
    def test_public_status_omits_token_chat_and_fingerprint(self):
        self.run_alerts()
        with patch.object(ta,'settings',return_value=CONFIG):status=ta.public_status(s.db)
        text=json.dumps(status)
        for secret in (CONFIG['token'],CONFIG['chat_id'],CONFIG['recipient_key']):self.assertNotIn(secret,text)
        self.assertEqual(status['last']['status'],'sent')


class TelegramTransportTests(unittest.TestCase):
    def test_send_payload_and_response_without_real_messages(self):
        response=BytesIO(json.dumps({'ok':True,'result':{'message_id':77}}).encode())
        with patch.object(ta.urllib.request,'urlopen',return_value=response) as request:
            self.assertEqual(ta.send(CONFIG,'test text'),{'status':'sent','message_id':77})
        body=json.loads(request.call_args.args[0].data)
        self.assertEqual(body['chat_id'],CONFIG['chat_id']);self.assertEqual(body['text'],'test text')
        self.assertTrue(body['link_preview_options']['is_disabled']);self.assertNotIn('parse_mode',body)
    def test_http_errors_are_sanitized(self):
        for code,status in [(401,'failed'),(403,'failed'),(500,'unknown'),(429,'retry')]:
            error=urllib.error.HTTPError('https://api.telegram.org/bot'+CONFIG['token'],code,'private',{},BytesIO(b'{"parameters":{"retry_after":9}}'))
            with patch.object(ta.urllib.request,'urlopen',side_effect=error):result=ta.send(CONFIG,'test')
            self.assertEqual(result['status'],status);self.assertNotIn(CONFIG['token'],json.dumps(result))
    def test_timeout_never_leaks_secret_url(self):
        with patch.object(ta.urllib.request,'urlopen',side_effect=TimeoutError(CONFIG['token'])):
            self.assertEqual(ta.send(CONFIG,'test')['status'],'unknown')
    def test_setup_helper_read_only_and_rejects_ambiguous_recipient(self):
        updates=[{'message':{'text':'/miri_setup_abcd1234','chat':{'type':'private','id':n},'from':{'id':n}}} for n in (1,2)]
        with patch.dict(os.environ,{'TELEGRAM_BOT_TOKEN':CONFIG['token']}),patch.object(telegram_setup,'lookup',side_effect=[{'username':'test_bot'},{'url':''},updates]) as lookup,patch.object(telegram_setup.time,'monotonic',side_effect=[0,1]),patch.object(telegram_setup.secrets,'token_hex',return_value='abcd1234'),patch('builtins.print') as output:
            self.assertEqual(telegram_setup.main(),1)
        self.assertEqual([call.args[1] for call in lookup.call_args_list],['getMe','getWebhookInfo','getUpdates'])
        self.assertIn('MULTIPLE_CHATS',str(output.call_args_list));self.assertNotIn(CONFIG['token'],str(output.call_args_list))
    def test_live_setup_code_ignores_clock_and_old_start(self):
        updates=[{'message':{'date':1,'text':'/start','chat':{'type':'private','id':1},'from':{'id':1}}},
                 {'message':{'date':1,'text':'/miri_setup_abcd1234','chat':{'type':'private','id':2},'from':{'id':2}}}]
        self.assertEqual(telegram_setup.matching_chats(updates,'/miri_setup_abcd1234'),{2})
        with patch.dict(os.environ,{'TELEGRAM_BOT_TOKEN':CONFIG['token']}),patch.object(telegram_setup,'lookup',side_effect=[{'username':'test_bot'},{'url':''},updates]),patch.object(telegram_setup.time,'monotonic',side_effect=[0,1]),patch.object(telegram_setup.secrets,'token_hex',return_value='abcd1234'),patch('builtins.print') as output:
            self.assertEqual(telegram_setup.main(),0)
        self.assertIn('SUCCESS',str(output.call_args_list))
    def test_setup_diagnoses_token_conflict_and_network_without_secret(self):
        for code in (401,409,429):
            error=urllib.error.HTTPError('https://api.telegram.org/bot'+CONFIG['token'],code,'secret',{},BytesIO())
            with patch.object(telegram_setup.urllib.request,'urlopen',side_effect=error):
                with self.assertRaises(telegram_setup.SetupError) as caught:telegram_setup.lookup(CONFIG['token'],'getMe')
            self.assertEqual(caught.exception.code,'HTTP_'+str(code));self.assertNotIn(CONFIG['token'],str(caught.exception))
        with patch.object(telegram_setup.urllib.request,'urlopen',side_effect=urllib.error.URLError(CONFIG['token'])):
            with self.assertRaisesRegex(telegram_setup.SetupError,'NETWORK_CONNECTION'):telegram_setup.lookup(CONFIG['token'],'getMe')
    def test_setup_does_not_remove_webhook(self):
        with patch.dict(os.environ,{'TELEGRAM_BOT_TOKEN':CONFIG['token']}),patch.object(telegram_setup,'lookup',side_effect=[{'username':'test_bot'},{'url':'https://private.example/secret'}]) as lookup,patch('builtins.print') as output:
            self.assertEqual(telegram_setup.main(),1)
        self.assertEqual([call.args[1] for call in lookup.call_args_list],['getMe','getWebhookInfo'])
        self.assertIn('WEBHOOK_ACTIVE',str(output.call_args_list));self.assertNotIn('private.example',str(output.call_args_list))


if __name__=='__main__':unittest.main()
