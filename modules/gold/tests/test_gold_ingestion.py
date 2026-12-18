"""Daily ingestion validation, real PostgreSQL atomicity and scheduling boundaries."""
import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from modules.gold.backend.ingestion import GoldHistoryCollector, GoldSourceError, JOB, parse_daily
from tests.postgres_fixture import PostgresTestCase, ROOT

NOW = datetime(2026,12,3,10,tzinfo=timezone.utc)
ROWS = [['2026-12-01',780,781,779,782],['2026-12-03',782,783,781,784]]


def response(rows=ROWS):
    result = Mock()
    result.__enter__ = Mock(return_value=result)
    result.__exit__ = Mock(return_value=False)
    result.read.return_value = json.dumps({'time':rows}).encode()
    return result


class ParseTests(TestCase):
    def test_source_order_and_decimal_precision(self):
        bars, rejected, deferred = parse_daily(b'{"time":[["2026-12-03",779.123456,786,776.02,791]]}',NOW)
        self.assertEqual((bars[0].open,bars[0].close,bars[0].low,bars[0].high),
                         (Decimal('779.123456'),Decimal(786),Decimal('776.02'),Decimal(791)))
        self.assertEqual((rejected,deferred),(0,0))

    def test_unclosed_future_and_bad_ohlc_are_never_imported(self):
        rows=ROWS+[['2026-12-04',1,1,1,1],['2026-11-30',10,12,11,13],
                   ['2026-11-29',True,1,1,1],['2026-11-28','NaN',1,1,1],
                   ['2026-11-27','1.1234567',1,1,2],['invalid',1,1,1,1]]
        bars,rejected,deferred=parse_daily(json.dumps({'time':rows}).encode(),NOW.replace(hour=8))
        self.assertEqual([b.trade_date.isoformat() for b in bars],['2026-12-01'])
        self.assertEqual((rejected,deferred),(6,1))

    def test_invalid_or_conflicting_payload_cannot_be_a_success(self):
        for payload in (b'[]',b'{}',b'{"time":[]}',b'bad',b'{"time":[["2026-12-03",0,1,0,1]]}',
                        json.dumps({'time':[ROWS[0],['2026-12-01',780,780,779,782]]}).encode()):
            with self.subTest(payload=payload),self.assertRaises(GoldSourceError):parse_daily(payload,NOW)
        bars,_,_=parse_daily(json.dumps({'time':[ROWS[0],ROWS[0]]}).encode(),NOW)
        self.assertEqual(len(bars),1)

    def test_network_request_is_bounded_and_targets_fixed_source(self):
        opener=Mock(return_value=response())
        collector=GoldHistoryCollector('not-connected',opener=opener)
        collector.fetch()
        self.assertEqual(opener.call_args.args[0].data,b'instid=Au99.99')
        self.assertEqual(opener.call_args.kwargs['timeout'],25)
        opener.return_value.read.return_value=b'x'*2_000_001
        with self.assertRaises(GoldSourceError):collector.fetch()

    def test_main_scheduler_modes_and_safe_cleanup(self):
        import main
        for no_scheduler,gold_only in ((True,False),(False,False),(False,True)):
            collector=Mock();collector.last_result={'status':'success'}
            with (patch.dict(os.environ,{'DLT_DATABASE_URL':'fake','PREDICTION_POLICY':'ai_seeded'},clear=True),
                  patch('server.database.connection'),patch('main.load_draws'),
                  patch('main.build_predict_function',return_value=(Mock(),'profile')),
                  patch('main.build_runner') as runner,patch('main.build_gold',return_value=(None,None)),
                  patch('main.build_gold_history_collector',return_value=collector),
                  patch('main.start_scheduler'),patch('main.serve') as serve):
                main.command_serve(SimpleNamespace(no_scheduler=no_scheduler,gold_history_only=gold_only,
                    admin_port=0,host='127.0.0.1',port=0))
                state=serve.call_args.kwargs['service_status']()
                self.assertEqual(state['gold_history_auto_update'],not no_scheduler)
                if no_scheduler:collector.start.assert_not_called()
                else:collector.start.assert_called_once();collector.stop_event.set.assert_called_once()
                self.assertEqual(runner.return_value.startup.call_count,int(not no_scheduler and not gold_only))
                self.assertEqual(state['scheduler_enabled'],not no_scheduler and not gold_only)

    def test_disabled_and_invalid_config(self):
        import main
        with patch.dict(os.environ,{'DLT_DATABASE_URL':'fake','GOLD_HISTORY_INTERVAL_MINUTES':'0'},clear=True):
            with self.assertRaises(ValueError):main.build_gold_history_collector()
        with patch.dict(os.environ,{'GOLD_HISTORY_ENABLED':'false'},clear=True):
            self.assertIsNone(main.build_gold_history_collector())
        with patch('sys.stderr'),self.assertRaises(SystemExit):
            main.build_parser().parse_args(['serve','--no-scheduler','--gold-history-only'])

    def test_background_thread_runs_at_startup_and_stops(self):
        collector=GoldHistoryCollector('not-connected')
        def run():
            collector.stop_event.set()
            return {'status':'success'}
        with patch.object(collector,'check_schema'),patch.object(collector,'run',side_effect=run) as check:
            thread=collector.start();thread.join(2)
            self.assertFalse(thread.is_alive());check.assert_called_once()


class IngestionPostgresTests(PostgresTestCase):
    def setUp(self):
        super().setUp()
        self.now=NOW
        self.opener=Mock(return_value=response())
        self.collector=GoldHistoryCollector(self.url,schema=self.schema,clock=lambda:self.now,opener=self.opener)
        with self.collector.connect() as db:
            for name in ('001_gold_daily_prices.sql','007_gold_history_ingestion.sql'):
                db.execute((ROOT/'deploy/sql'/name).read_text('utf-8').replace('public.',self.schema+'.'),prepare=False)

    def test_hole_backfill_noop_revision_and_optional_field_preservation(self):
        first=self.collector.run()
        self.assertEqual((first['added'],first['revised']),(2,0))
        with self.collector.connect() as db:
            db.execute("UPDATE gold_daily_prices SET volume_kg=100,turnover_cny=200 WHERE trade_date='2026-12-01'")
            before=db.execute("SELECT updated_at FROM gold_daily_prices WHERE trade_date='2026-12-01'").fetchone()['updated_at']
        second=self.collector.run(force=True)
        self.assertEqual((second['added'],second['revised']),(0,0))
        with self.collector.connect() as db:
            self.assertEqual(db.execute("SELECT updated_at FROM gold_daily_prices WHERE trade_date='2026-12-01'").fetchone()['updated_at'],before)
        self.now+=timedelta(hours=1)
        self.opener.return_value=response([['2026-12-01',780,780,779,782],['2026-12-02',781,782,780,783],ROWS[1]])
        third=self.collector.run()
        self.assertEqual((third['added'],third['revised']),(1,1))
        with self.collector.connect() as db:
            row=db.execute("SELECT * FROM gold_daily_prices WHERE trade_date='2026-12-01'").fetchone()
            self.assertEqual((row['volume_kg'],row['turnover_cny']),(100,200))
            self.assertEqual(row['close_price'],780)

    def test_failed_fetch_retry_persists_across_restart(self):
        self.opener.side_effect=TimeoutError('private upstream data')
        self.assertEqual(self.collector.run()['status'],'failed')
        restarted=GoldHistoryCollector(self.url,schema=self.schema,clock=lambda:self.now,opener=self.opener)
        self.assertEqual(restarted.run()['status'],'not_due_or_busy')
        self.assertEqual(self.opener.call_count,1)
        with self.collector.connect() as db:
            row=db.execute("SELECT * FROM gold_history_ingestion_state").fetchone()
            self.assertEqual(row['last_error'],'TimeoutError')
            self.assertIsNone(row['last_success_at'])
        self.now+=timedelta(minutes=16);self.opener.side_effect=None
        self.assertEqual(restarted.run()['added'],2)

    def test_expired_lease_cannot_commit_and_old_observation_cannot_overwrite(self):
        token=self.collector.claim(self.now)
        self.collector.check_schema()
        self.assertEqual(self.collector.last_result['status'],'running')
        self.assertIsNone(self.collector.claim(self.now,force=True))
        self.now+=timedelta(minutes=6)
        new=self.collector.claim(self.now)
        bars,rejected,deferred=parse_daily(json.dumps({'time':ROWS}).encode(),self.now)
        self.assertEqual(self.collector.store(token,bars,self.now,0,0)['status'],'lease_lost')
        self.assertEqual(self.collector.store(new,bars,self.now,0,0)['added'],2)
        earlier=self.now-timedelta(hours=1)
        altered,_,_=parse_daily(json.dumps({'time':[['2026-12-01',780,780,779,782]]}).encode(),self.now)
        token=self.collector.claim(self.now,force=True)
        self.assertEqual(self.collector.store(token,altered,earlier,0,0)['revised'],0)

    def test_database_error_rolls_back_entire_batch_and_saves_retry(self):
        with self.collector.connect() as db:
            db.execute("ALTER TABLE gold_daily_prices ADD CONSTRAINT test_reject CHECK(close_price<>783)")
        self.assertEqual(self.collector.run()['status'],'failed')
        with self.collector.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) AS n FROM gold_daily_prices").fetchone()['n'],0)
            self.assertEqual(db.execute("SELECT status FROM gold_history_ingestion_state").fetchone()['status'],'failed')
