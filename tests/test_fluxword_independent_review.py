import uuid
import psycopg
from psycopg import sql
from tests.postgres_fixture import PostgresTestCase,ROOT

class IndependentReviewMigrationTests(PostgresTestCase):
    def test_seeds_only_actual_skills_and_replay_preserves_upgraded_schedule(self):
        with psycopg.connect(self.url,autocommit=True) as db:
            db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(self.schema)))
            db.execute((ROOT/'deploy/sql/015_fluxword_practice_events.sql').read_text('utf-8').replace('public.',self.schema+'.'),prepare=False)
            user=db.execute("INSERT INTO fluxword_users(username,password) VALUES ('independent-fixture','retained-hash') RETURNING id").fetchone()[0]
            source=db.execute("INSERT INTO fluxword_dictionary_sources(repository,version,license,file_name,file_sha256) VALUES ('fixture','v1','CC0','fixture.csv',repeat('0',64)) RETURNING id").fetchone()[0]
            word=db.execute("INSERT INTO fluxword_dictionary_words(word,normalized_word,meaning_zh,source_id) VALUES ('fixture','fixture','原释义',%s) RETURNING id",(source,)).fetchone()[0]
            db.execute("INSERT INTO fluxword_user_learning_progress(user_id,word_id,interval_days,ease_factor,repetitions,next_review_at) VALUES (%s,%s,30,2.5,8,clock_timestamp()+interval '30 days')",(user,word))
            db.execute("INSERT INTO fluxword_user_practice_events(user_id,event_id,word_id,kind,correct,occurred_at_ms) VALUES (%s,%s,%s,'meaning',true,1000)",(user,uuid.uuid4(),word))
            migration=(ROOT/'deploy/sql/019_fluxword_independent_review.sql').read_text('utf-8').replace('public.',self.schema+'.')
            db.execute(migration,prepare=False)
            self.assertEqual(db.execute('SELECT kind,repetitions FROM fluxword_user_skill_progress').fetchall(),[('meaning',1)])
            self.assertEqual(db.execute('SELECT repetitions FROM fluxword_user_learning_progress').fetchone()[0],8)
            db.execute('UPDATE fluxword_user_skill_progress SET repetitions=7,interval_days=30')
            db.execute(migration,prepare=False)
            self.assertEqual(db.execute('SELECT repetitions,interval_days FROM fluxword_user_skill_progress').fetchone(),(7,30))
            self.assertEqual(db.execute('SELECT count(*) FROM fluxword_user_practice_events').fetchone()[0],1)
