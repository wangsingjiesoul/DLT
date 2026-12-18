from pathlib import Path
import psycopg
from psycopg import sql
from tests.postgres_fixture import PostgresTestCase

class ShortcutMigrationTests(PostgresTestCase):
    def test_additive_custom_keys_replay_and_database_validation(self):
        root=Path(__file__).resolve().parents[1]
        migration=(root/'deploy/sql/017_fluxword_custom_shortcuts.sql').read_text('utf-8').replace('public.',self.schema+'.')
        with psycopg.connect(self.url,autocommit=True) as db:
            db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(self.schema)))
            db.execute((root/'deploy/sql/008_fluxword_learning_details.sql').read_text('utf-8').replace('public.',self.schema+'.'),prepare=False)
            db.execute((root/'deploy/sql/014_fluxword_spelling_shortcut.sql').read_text('utf-8').replace('public.',self.schema+'.'),prepare=False)
            user=db.execute("INSERT INTO fluxword_users(username,password) VALUES ('shortcut-fixture','fixture-hash') RETURNING id").fetchone()[0]
            db.execute("INSERT INTO fluxword_user_preferences(user_id,daily_goal,spelling_shortcut,version) VALUES (%s,50,'F2',7)",(user,))
            db.execute(migration,prepare=False)
            self.assertEqual(db.execute('SELECT daily_goal,spelling_shortcut,spelling_close_shortcut,previous_word_shortcut,next_word_shortcut,version FROM fluxword_user_preferences WHERE user_id=%s',(user,)).fetchone(),(50,'F2','Escape','ArrowLeft','ArrowRight',7))
            db.execute("UPDATE fluxword_user_preferences SET spelling_shortcut='Space',spelling_close_shortcut='Space',previous_word_shortcut='Ctrl+Alt+P',next_word_shortcut='Ctrl+Alt+N' WHERE user_id=%s",(user,))
            db.execute(migration,prepare=False)
            self.assertEqual(db.execute('SELECT spelling_shortcut,spelling_close_shortcut,next_word_shortcut,version FROM fluxword_user_preferences WHERE user_id=%s',(user,)).fetchone(),('Space','Space','Ctrl+Alt+N',7))
            for invalid in ['Ctrl+R','Alt+F4','Alt+Ctrl+Q','Ctrl+','not-a-key']:
                with self.assertRaises(psycopg.errors.CheckViolation):
                    db.execute('UPDATE fluxword_user_preferences SET next_word_shortcut=%s WHERE user_id=%s',(invalid,user))
