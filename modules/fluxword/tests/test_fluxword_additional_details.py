import unittest
from modules.fluxword.scripts.enrich_fluxword_additional_details import select_additional_pairs
from tests.postgres_fixture import PostgresTestCase
from pathlib import Path
import psycopg
from psycopg import sql

class AdditionalDetailsTests(unittest.TestCase):
    def test_short_complete_sentences_phrases_exact_boundaries_and_current_sentence(self):
        chinese=[['1','cmn','请放轻松。','zh'],['2','cmn','我每天吃一个苹果。','zh'],['3','cmn','这个没有署名。',r'\N']]
        links=[['1','10'],['2','20'],['3','30']]
        english=[['10','eng','Please take care.','en'],['20','eng','I eat an apple every day.','en'],['30','eng','There is a banana here.','en']]
        result=select_additional_pairs(chinese,links,english,{'take care','care','car','pine','banana','apple'},{})
        self.assertEqual(set(result),{'take care','care','apple'})
        self.assertEqual(result['take care'][1:5],('Please take care.','10','en','请放轻松。'))
    def test_punctuation_cannot_join_phrase_and_unlinked_sentences_are_rejected(self):
        result=select_additional_pairs([['1','cmn','他们照顾这里。','zh']],[['1','10']],
          [['10','eng','They take, care here.','en'],['20','eng','Please take care.','en']],{'take care'},{})
        self.assertEqual(result,{})
    def test_existing_exact_sentence_wins_over_shorter_sentence(self):
        current='Please take care of yourself.'
        result=select_additional_pairs([['1','cmn','请保重。','zh']],[['1','10'],['1','11']],
          [['10','eng','Please take care.','en'],['11','eng',current,'en']],{'take care'},{'take care':current})
        self.assertEqual(result['take care'][1],current)

class AdditionalDetailsMigrationTests(PostgresTestCase):
    def test_clean_seed_replay_and_reviewed_content_preservation(self):
        root=Path(__file__).resolve().parents[3]
        with psycopg.connect(self.url,autocommit=True) as db:
            db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(self.schema)))
            for name in ['008_fluxword_learning_details.sql','005_seed_fluxword_data.sql','009_seed_fluxword_details.sql','010_fluxword_example_translations.sql','011_seed_fluxword_translations.sql','016_seed_fluxword_additional_details.sql']:
                db.execute((root/'deploy/sql'/name).read_text('utf-8').replace('public.',self.schema+'.'),prepare=False)
            self.assertEqual(db.execute("SELECT count(*),count(example),count(example_translation) FROM fluxword_dictionary_words").fetchone(),(7731,6497,5382))
            db.execute("UPDATE fluxword_dictionary_words SET example='My reviewed sentence.',example_translation='我的审定译文。' WHERE normalized_word='await'")
            db.execute((root/'deploy/sql/016_seed_fluxword_additional_details.sql').read_text('utf-8').replace('public.',self.schema+'.'),prepare=False)
            self.assertEqual(db.execute("SELECT example,example_translation FROM fluxword_dictionary_words WHERE normalized_word='await'").fetchone(),('My reviewed sentence.','我的审定译文。'))
