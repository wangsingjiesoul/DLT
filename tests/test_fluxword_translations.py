"""Translation migration replay against a complete book seed in a disposable schema."""
from pathlib import Path
import psycopg
from psycopg import sql
from tests.postgres_fixture import PostgresTestCase

ROOT=Path(__file__).resolve().parents[1]

class TranslationMigrationTests(PostgresTestCase):
    def test_clean_seed_replay_and_reviewed_content_preservation(self):
        with psycopg.connect(self.url,autocommit=True) as db:
            db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(self.schema)))
            for name in ['008_fluxword_learning_details.sql','005_seed_fluxword_data.sql','009_seed_fluxword_details.sql','010_fluxword_example_translations.sql','011_seed_fluxword_translations.sql']:
                db.execute((ROOT/'deploy/sql'/name).read_text('utf-8').replace('public.',self.schema+'.'),prepare=False)
            self.assertEqual(db.execute('SELECT count(*),count(example),count(example_translation) FROM fluxword_dictionary_words').fetchone(),(7731,6474,5340))
            user=db.execute("INSERT INTO fluxword_users(username,password) VALUES ('translation-test','test-hash') RETURNING id").fetchone()[0]
            word=db.execute("SELECT id FROM fluxword_dictionary_words WHERE normalized_word='apple'").fetchone()[0]
            db.execute("INSERT INTO fluxword_user_learning_progress(user_id,word_id,repetitions,personal_example,personal_example_translation) VALUES (%s,%s,9,'Private sentence.','私人例句。')",(user,word))
            db.execute("UPDATE fluxword_dictionary_words SET example='A reviewed English example.',example_translation=NULL WHERE id=%s",(word,))
            for name in ['010_fluxword_example_translations.sql','011_seed_fluxword_translations.sql']:
                db.execute((ROOT/'deploy/sql'/name).read_text('utf-8').replace('public.',self.schema+'.'),prepare=False)
            self.assertEqual(db.execute('SELECT example,example_translation FROM fluxword_dictionary_words WHERE id=%s',(word,)).fetchone(),('A reviewed English example.',None))
            self.assertEqual(db.execute('SELECT repetitions,personal_example,personal_example_translation FROM fluxword_user_learning_progress WHERE user_id=%s',(user,)).fetchone(),(9,'Private sentence.','私人例句。'))
