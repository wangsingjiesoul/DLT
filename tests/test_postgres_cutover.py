import copy
import json
import os
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.request import urlopen, Request
from urllib.error import HTTPError

import psycopg
import main
from modules.dlt.backend.database import connection, save_draws, load_draws, read_state, save_state, claim_attempt, finish_attempt, latest_draw_overview
from modules.dlt.backend.runtime import GenerationBlocked, OperationBusy, PredictionStore, operation_lock
from modules.dlt.backend.data import draws_fingerprint
from modules.dlt.backend.journal import PredictionJournal
from modules.dlt.backend.automation import AutomationRunner
from modules.dlt.backend.updater import add_manual_draw, update_data, UpdateError
from modules.gold.backend.quotes import GoldHourlyRunner
from server.web import create_handler
from tests.fixtures import make_prediction, history_rows
from tests.postgres_fixture import PostgresTestCase
from modules.dlt.tests.test_ai_seeded import SeedClient

ROWS=[{"issue":"26121","date":"2026-10-24","front":["06","08","19","24","25"],"back":["01","08"]}]


class CutoverTests(PostgresTestCase):
    def setUp(self):
        super().setUp()
        save_draws(ROWS)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def test_draws_no_files_and_manual_correction_protection(self):
        self.assertEqual(load_draws(),ROWS)
        corrected={**ROWS[0],"back":["01","12"]}
        with self.assertRaises(ValueError): add_manual_draw(self.root/'unused',corrected)
        add_manual_draw(self.root/'unused',corrected,confirm_replace=True)
        self.assertEqual(load_draws(),[corrected])
        with patch('modules.dlt.backend.updater.fetch_history',return_value=ROWS), self.assertRaises(UpdateError):
            update_data(self.root/'unused')
        self.assertEqual(read_state(Path('manual_draws.json')),{'26121':corrected})
        self.assertEqual(list(self.root.iterdir()),[])

    def test_remote_correction_and_future_rejection(self):
        corrected={**ROWS[0],"back":["01","12"]}
        with patch('modules.dlt.backend.updater.fetch_history',return_value=[corrected]):
            self.assertEqual(update_data(self.root/'unused')['updated'],1)
        with patch('modules.dlt.backend.updater.fetch_history',return_value=[{**corrected,'date':'2099-01-01'}]),self.assertRaises(UpdateError):
            update_data(self.root/'unused')
        self.assertEqual(load_draws(),[corrected])

    def test_ai_reservation_committed_before_call_and_failures_survive_restart(self):
        def fail(_):
            self.assertEqual(read_state(Path('ai_attempts.json'))['26121']['status'],'running')
            raise RuntimeError('mock upstream failure')
        fn=Mock(side_effect=fail)
        with self.assertRaises(RuntimeError): PredictionStore(self.root,fn,'test').generate(ROWS)
        for profile in ('test','new-model'):
            with self.assertRaises(GenerationBlocked): PredictionStore(self.root,fn,profile).generate(ROWS)
        self.assertEqual(fn.call_count,1)
        self.assertEqual(list(self.root.iterdir()),[])

    def test_manual_cooldown_and_three_total_attempts(self):
        fn=Mock(side_effect=RuntimeError('mock failure'))
        for i in range(3):
            with patch('modules.dlt.backend.runtime.time.time',return_value=10000+i*601):
                with self.assertRaises(RuntimeError): PredictionStore(self.root,fn,'test').generate(ROWS,manual_retry=True)
                with self.assertRaises(GenerationBlocked): PredictionStore(self.root,fn,'test').generate(ROWS,manual_retry=True)
        with patch('modules.dlt.backend.runtime.time.time',return_value=999999),self.assertRaises(GenerationBlocked):
            PredictionStore(self.root,fn,'changed').generate(ROWS,manual_retry=True)
        self.assertEqual(fn.call_count,3)

    def test_concurrent_reservation_and_late_completion(self):
        barrier=threading.Barrier(2); results=[]
        def claim():
            barrier.wait()
            try: results.append(claim_attempt('26121',manual_retry=False,now=10000))
            except GenerationBlocked: results.append('blocked')
        threads=[threading.Thread(target=claim) for _ in range(2)]
        for t in threads:t.start()
        for t in threads:t.join(15)
        self.assertEqual(results.count('blocked'),1)
        token=next(r for r in results if r!='blocked')
        newer=claim_attempt('26121',manual_retry=True,now=10601)
        with self.assertRaises(RuntimeError):finish_attempt('26121',token,'success')
        finish_attempt('26121',newer,'failed')

    def test_session_lock_exclusive_and_released(self):
        with operation_lock(self.root):
            with self.assertRaises(OperationBusy):
                with operation_lock(self.root):pass
        with operation_lock(self.root):pass

    def test_journal_dedup_immutability_checksum_and_revisions(self):
        j=PredictionJournal(self.root,clock=lambda:datetime(2026,10,25,tzinfo=timezone.utc))
        p={**make_prediction(),'data_fingerprint':draws_fingerprint(ROWS)}
        identity=j.record(p,known_draws=ROWS)
        self.assertEqual(j.record(p,known_draws=ROWS),identity)
        actual={**ROWS[0],'issue':'26122','date':'2026-10-26'}
        save_draws([actual])
        self.assertEqual(latest_draw_overview(), {
            "issue":"26122", "date":"2026-10-26", "archived":True, "status":None
        })
        self.assertEqual(j.reconcile([actual])['new_evaluations'],1)
        self.assertEqual(latest_draw_overview()["status"], "matched")
        self.assertEqual(j.reconcile([actual])['new_evaluations'],0)
        j.reconcile([{**actual,'back':['01','12']}]);j.reconcile([actual])
        item=j.snapshot()['items'][0]
        self.assertEqual(item['evaluation_revision'],3)
        self.assertTrue(item['prospective']);self.assertEqual(item['simulated_cost_yuan'],9)
        for statement in ('DELETE FROM dlt_predictions','UPDATE dlt_predictions SET body=\'{}\'','TRUNCATE dlt_predictions CASCADE'):
            with self.assertRaises(psycopg.Error):
                with connection() as db:db.execute(statement)
        self.assertEqual(j.snapshot()['total'],1)

    def test_cache_published_after_journal_and_reused(self):
        fn=Mock(side_effect=lambda _:make_prediction())
        for _ in range(3):
            result=PredictionStore(self.root,fn,'test').generate(ROWS)
        self.assertEqual(fn.call_count,1)
        self.assertEqual(PredictionJournal(self.root).snapshot()['items'][0]['id'],result['journal_id'])
        self.assertEqual(read_state(Path('latest_prediction.json'))['journal_id'],result['journal_id'])
        self.assertEqual(list(self.root.iterdir()),[])

    def test_journal_failure_never_publishes_or_refunds_attempt(self):
        fn=Mock(return_value=make_prediction())
        with patch('modules.dlt.backend.runtime.PredictionJournal.record',side_effect=RuntimeError('mock DB failure')):
            with self.assertRaises(RuntimeError):PredictionStore(self.root,fn,'test').generate(ROWS)
        self.assertEqual(read_state(Path('latest_prediction.json')), {})
        with self.assertRaises(GenerationBlocked):PredictionStore(self.root,fn,'test').generate(ROWS)
        self.assertEqual(fn.call_count,1)

    def test_notification_dedup_retry_limit_and_revisions(self):
        a=Mock();a.notification_id='first';a.send_event.side_effect=TimeoutError('mock')
        b=Mock();b.notification_id='second'
        runner=AutomationRunner(data_path=self.root/'unused',runtime_dir=self.root,predict_func=Mock(),notifiers=[a,b])
        with operation_lock(self.root):runner._event('test','title','message')
        for _ in range(4): runner.retry_notifications()
        self.assertEqual(a.send_event.call_count,3);self.assertEqual(b.send_event.call_count,1)
        event=read_state(Path('notification_events.json'))['test']
        self.assertEqual(event['sent'],['second']);self.assertEqual(event['attempts']['first'],3)
        runner2=AutomationRunner(data_path=self.root/'unused',runtime_dir=self.root,predict_func=Mock(),notifiers=[a,b])
        runner2.retry_notifications();self.assertEqual(b.send_event.call_count,1)
        runner._event('prediction:test','title','',prediction={'data_fingerprint':'one'})
        runner._event('prediction:test','title','',prediction={'data_fingerprint':'two'})
        with connection() as db:
            rows=db.execute("SELECT revision,obsolete FROM dlt_notification_events WHERE event_key='prediction:test' ORDER BY revision").fetchall()
        self.assertEqual(rows,[{'revision':1,'obsolete':True},{'revision':2,'obsolete':False}])

    def test_automation_ai_seeded_ten_tickets_notification_once(self):
        client=SeedClient(); notifier=Mock();notifier.notification_id='test'
        rows=history_rows(205);save_draws(rows)
        from modules.dlt.backend.predictor import generate_prediction,prediction_profile
        runner=AutomationRunner(data_path=self.root/'unused',runtime_dir=self.root,
            predict_func=lambda d:generate_prediction(d,ai_selector=client,candidate_count=100),
            profile=prediction_profile(client),notifier=notifier)
        runner.run(update=False);runner.run(update=False)
        self.assertEqual(len(client.requests),1)
        self.assertEqual(notifier.send.call_count,1)
        self.assertEqual(len(notifier.send.call_args.args[0]['recommendations']),10)

    def test_read_only_http_never_calls_predict_and_no_legacy_files(self):
        predict=Mock(side_effect=AssertionError('must never call AI'))
        handler=create_handler(data_path=self.root/'unused',runtime_dir=self.root,web_root=Path('.'),predict_func=predict)
        with ThreadingHTTPServer(('127.0.0.1',0),handler) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{server.server_port}'
            try:
                self.assertEqual(json.load(urlopen(base+'/api/health'))['draw_count'],1)
                self.assertEqual(json.load(urlopen(base+'/api/history/overview')), {
                    "draw":{"issue":"26121", "date":"2026-10-24", "archived":False, "status":None}
                })
                self.assertEqual(json.load(urlopen(base+'/api/journal'))['total'],0)
                with self.assertRaises(HTTPError) as err:urlopen(base+'/api/prediction')
                self.assertEqual(err.exception.code,503)
                self.assertEqual(json.load(err.exception)['code'],'prediction_pending')
            finally:server.shutdown();thread.join(3)
        predict.assert_not_called();self.assertEqual(list(self.root.iterdir()),[])

    def test_no_config_never_reads_legacy_json(self):
        (self.root/'ai_attempts.json').write_text('{}')
        with patch.dict(os.environ,{'DLT_DATABASE_URL':''}):
            with self.assertRaises(RuntimeError):read_state(self.root/'ai_attempts.json')
            with self.assertRaises(RuntimeError):load_draws()

    def test_gold_claims_hour_and_quote_across_restart_and_uncertain_send(self):
        now=datetime.fromisoformat('2026-12-03T09:30:00+08:00')
        at=now.replace(hour=10,minute=59)
        quote={'market':'domestic','quote_currency':'CNY','unit':'gram','is_stale':False,
               'computed_at':at.isoformat(),'fetched_at':at.isoformat(),'delayed_minutes':None,'price':'780.00','price_cny_per_gram':'780.00',
               'symbol':'Au99.99','provider':'mock','name':'国内金价'}
        client=Mock(); client.fetch.return_value={'quotes':[quote]}
        notify=Mock(); notify.send_event.side_effect=TimeoutError('mock uncertain delivery')
        runner=GoldHourlyRunner(client,notify,self.root,clock=lambda:now)
        self.assertEqual(runner.tick(now),'waiting')
        self.assertEqual(runner.tick(at),'send_failed')
        self.assertEqual(runner.tick(at),'duplicate')
        restarted=GoldHourlyRunner(client,notify,self.root,clock=lambda:at)
        self.assertEqual(restarted.tick(at+timedelta(minutes=1)),'skipped_unchanged_quote')
        self.assertEqual(notify.send_event.call_count,1)
        self.assertEqual(list(self.root.iterdir()),[])
