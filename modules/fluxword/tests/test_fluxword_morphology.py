"""Morphology accuracy guards and replay in isolated PostgreSQL schemas."""
import unittest
from pathlib import Path
import psycopg
from psycopg import sql
from modules.fluxword.scripts.enrich_fluxword_morphology import build, spelling, export_sql
from tests.postgres_fixture import PostgresTestCase

ROOT=Path(__file__).resolve().parents[3]
WORDS={'happy':'快乐的','happiness':'幸福','unhappy':'不快乐的','help':'帮助','helpful':'有帮助的',
    'unhelpful':'无帮助的','biology':'生物学','transport':'运输','flower':'花','flow':'流动',
    'summer':'夏天','sum':'总和','understand':'理解','stand':'站','business':'商业','busy':'忙的'}
LINES=['happy\thappiness\tJ\tN\tness\tsuffix','happy\tunhappy\tJ\tJ\tun\tprefix',
    'help\thelpful\tV\tJ\tful\tsuffix','helpful\tunhelpful\tJ\tJ\tun\tprefix',
    'flow\tflower\tV\tN\ter\tsuffix','sum\tsummer\tV\tN\ter\tsuffix',
    'stand\tunderstand\tV\tV\tunder\tprefix','busy\tbusiness\tJ\tN\tness\tsuffix']

class MorphologyTests(unittest.TestCase):
    def test_spelling_and_layered_derivations_keep_the_real_base(self):
        morphemes,analyses=build(WORDS,LINES)
        happiness=analyses['happiness']
        self.assertEqual(happiness['parts'][0],{'key':'base:happy','surface':'happi'})
        self.assertIn('y → i',happiness['steps'][0]['change_zh'])
        self.assertEqual([p['key'] for p in analyses['unhelpful']['parts']],['prefix:un','base:help','suffix:ful'])
        self.assertEqual(len(analyses['unhelpful']['steps']),2)
        self.assertTrue(all(m['meaning_zh'] for m in morphemes.values()))
        self.assertEqual(analyses['biology']['analysis_type'],'etymological')
        self.assertEqual(analyses['transport']['parts'][-1]['key'],'root:port')

    def test_misleading_homographs_and_arbitrary_splits_are_not_published(self):
        _,analyses=build(WORDS,LINES+['happy\thappilybad\tJ\tR\tly\tsuffix'])
        for word in ['flower','summer','understand','business','happilybad']:self.assertNotIn(word,analyses)
        self.assertIsNone(spelling('corner','cornery','er','suffix'))
        self.assertEqual(spelling('make','maker','er','suffix')[0],'mak')
        self.assertEqual(spelling('run','runner','er','suffix')[0],'runn')

    def test_competing_parents_are_not_guessed(self):
        words={'able':'能够','disable':'使失去能力','disab':'测试词基'}
        _,analyses=build(words,['able\tdisable\tJ\tV\tdis\tprefix','disab\tdisable\tN\tV\tle\tsuffix'])
        self.assertIn('disable',analyses) # unknown affixes do not create spurious candidates
        words={'helpful':'有帮助的','unhelp':'测试基础形式','unhelpful':'无帮助的'}
        _,analyses=build(words,['helpful\tunhelpful\tJ\tJ\tun\tprefix','unhelp\tunhelpful\tN\tJ\tful\tsuffix'])
        self.assertNotIn('unhelpful',analyses)

class MorphologyMigrationTests(PostgresTestCase):
    def test_seed_replay_preserves_reviewed_and_hidden_data_and_meanings_are_live(self):
        with psycopg.connect(self.url,autocommit=True) as db:
            db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(self.schema)))
            for name in ['005_seed_fluxword_data.sql','012_fluxword_morphology.sql','013_seed_fluxword_morphology.sql']:
                db.execute((ROOT/'deploy/sql'/name).read_text('utf-8').replace('public.',self.schema+'.'),prepare=False)
            before=db.execute('SELECT count(*) FROM fluxword_morphology_details').fetchone()[0]
            self.assertGreater(before,1000)
            pieces=db.execute("SELECT morphology->'parts' FROM fluxword_morphology_details m JOIN fluxword_dictionary_words w ON w.id=m.word_id WHERE w.word='happiness'").fetchone()[0]
            self.assertEqual(pieces[0]['form'],'happy');self.assertTrue(pieces[1]['meaning_zh'])
            db.execute("UPDATE fluxword_morphemes SET meaning_zh='人工修订后缀含义',review_status='reviewed' WHERE key='suffix:ness'")
            db.execute("UPDATE fluxword_word_morphology SET note_zh='人工审定',review_status='reviewed' WHERE word_id=(SELECT id FROM fluxword_dictionary_words WHERE word='happiness')")
            db.execute("UPDATE fluxword_word_morphology SET review_status='hidden' WHERE word_id=(SELECT id FROM fluxword_dictionary_words WHERE word='helpful')")
            for name in ['012_fluxword_morphology.sql','013_seed_fluxword_morphology.sql']:
                db.execute((ROOT/'deploy/sql'/name).read_text('utf-8').replace('public.',self.schema+'.'),prepare=False)
            record=db.execute("SELECT morphology FROM fluxword_morphology_details m JOIN fluxword_dictionary_words w ON w.id=m.word_id WHERE w.word='happiness'").fetchone()[0]
            self.assertEqual(record['note_zh'],'人工审定');self.assertEqual(record['parts'][1]['meaning_zh'],'人工修订后缀含义')
            self.assertEqual(db.execute('SELECT count(*) FROM fluxword_morphology_details').fetchone()[0],before-1)
            db.execute("UPDATE fluxword_morphemes SET review_status='hidden' WHERE key='base:happy'")
            self.assertIsNone(db.execute("SELECT 1 FROM fluxword_morphology_details m JOIN fluxword_dictionary_words w ON w.id=m.word_id WHERE w.word='happiness'").fetchone())

if __name__=='__main__':unittest.main()
