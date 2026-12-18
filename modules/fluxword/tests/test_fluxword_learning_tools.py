"""Learning tools migration, backup integrity and read-only operations checks."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import psycopg
from psycopg import sql
from tests.postgres_fixture import PostgresTestCase, ROOT
from scripts import postgres_backup as backup
from server.web import health_payload
from tests.test_site import site, request


class LearningToolsMigrationTests(PostgresTestCase):
    def test_replay_preserves_accounts_preferences_and_private_notes(self):
        with psycopg.connect(self.url, autocommit=True) as db:
            db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(self.schema)))
            for name in ('008_fluxword_learning_details.sql', '015_fluxword_practice_events.sql'):
                db.execute((ROOT/'deploy/sql'/name).read_text('utf-8').replace('public.',self.schema+'.'),prepare=False)
            user=db.execute("INSERT INTO fluxword_users(username,password) VALUES ('tools-fixture','retained-hash') RETURNING id").fetchone()[0]
            source=db.execute("INSERT INTO fluxword_dictionary_sources(repository,version,license,file_name,file_sha256) VALUES ('fixture','v1','CC0','fixture.csv',%s) RETURNING id",('0'*64,)).fetchone()[0]
            word=db.execute("INSERT INTO fluxword_dictionary_words(word,normalized_word,meaning_zh,source_id) VALUES ('fixture','fixture','原释义',%s) RETURNING id",(source,)).fetchone()[0]
            db.execute("INSERT INTO fluxword_user_preferences(user_id,daily_goal,version) VALUES (%s,50,7)",(user,))
            migration=(ROOT/'deploy/sql/018_fluxword_learning_tools.sql').read_text('utf-8').replace('public.',self.schema+'.')
            db.execute(migration,prepare=False)
            db.execute("INSERT INTO fluxword_user_word_notes(user_id,word_id,meaning,favorite,removed) VALUES (%s,%s,'我的释义',true,true)",(user,word))
            db.execute(migration,prepare=False)
            self.assertEqual(db.execute('SELECT password FROM fluxword_users WHERE id=%s',(user,)).fetchone()[0],'retained-hash')
            self.assertEqual(db.execute('SELECT daily_goal,version,speech_provider FROM fluxword_user_preferences WHERE user_id=%s',(user,)).fetchone(),(50,7,'browser'))
            self.assertEqual(db.execute('SELECT meaning,favorite,removed FROM fluxword_user_word_notes').fetchone(),('我的释义',True,True))
            self.assertEqual(db.execute('SELECT meaning_zh FROM fluxword_dictionary_words WHERE id=%s',(word,)).fetchone()[0],'原释义')


class OperationsTests(unittest.TestCase):
    def test_backup_failure_preserves_existing_archive_and_cleans_partial(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory=Path(temporary);existing=directory/'retained.dump';existing.write_bytes(b'existing')
            def fail(_name,args,_url,**_kwargs):
                Path(args[-1]).write_bytes(b'partial')
                raise RuntimeError('fixture failure')
            with patch.object(backup,'run_pg',side_effect=fail),self.assertRaises(RuntimeError):
                backup.create_backup('fixture',directory)
            self.assertEqual(list(directory.iterdir()),[existing])
            self.assertEqual(existing.read_bytes(),b'existing')

    def test_tampered_backup_is_rejected_before_any_database_connection(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'fixture.dump';path.write_bytes(b'PGDMP-good')
            path.with_suffix('.manifest.json').write_text(json.dumps({'file':path.name,'sha256':backup.digest(path)}),'utf-8')
            path.write_bytes(b'PGDMP-tampered')
            with patch('psycopg.connect') as connect,self.assertRaisesRegex(ValueError,'integrity'):
                backup.verify_backup(path,'postgresql://fixture@localhost/production')
            connect.assert_not_called()

    def test_version_is_read_only_and_contains_no_credentials(self):
        with site() as (port,gold,predict):
            status,headers,body=request(port,'/api/version')
            self.assertEqual(status,200)
            self.assertEqual(json.loads(body)['module'],'dlt')
            self.assertNotIn(b'password',body.lower())
            self.assertEqual(headers['Cache-Control'],'no-store')
            gold.fetch.assert_not_called();predict.assert_not_called()

    def test_health_detects_each_enabled_dead_scheduler(self):
        draws=[{'issue':'fixture'}]
        for enabled,alive in [('scheduler_enabled','scheduler_alive'),('gold_notify_enabled','gold_scheduler_alive'),('gold_history_auto_update','gold_history_scheduler_alive')]:
            self.assertEqual(health_payload(draws,{enabled:True,alive:False})['status'],'degraded')
            self.assertEqual(health_payload(draws,{enabled:False,alive:False})['status'],'ok')
