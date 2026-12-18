import bz2,unittest
from modules.fluxword.scripts.enrich_fluxword import select_examples
from modules.fluxword.scripts.enrich_fluxword_translations import select_pairs

class EnrichmentTest(unittest.TestCase):
    def test_uses_complete_source_sentences_and_exact_words(self):
        raw=bz2.compress(('1\teng\tI eat an apple every day.\n'
          '2\teng\tThe pineapple is on the table.\n'
          '3\teng\tApple\n'
          '4\teng\tThere is an apple here.\n'
          '5\tfra\tThere is an apple here.\n').encode())
        found=select_examples(raw,{'apple','pine','pineapple'})
        self.assertEqual(found['apple'],('There is an apple here.','4'))
        self.assertNotIn('pine',found)
        self.assertEqual(found['pineapple'][1],'2')

    def test_only_direct_bilingual_links_with_authors_and_exact_words(self):
        chinese=[['1','cmn','我每天吃一个苹果。','translator'],['2','cmn','我有一个菠萝。','other'],['3','cmn','没有署名的句子。',r'\N']]
        links=[['1','10'],['2','20'],['3','30']]
        english=[['10','eng','I eat an apple every day.','writer'],['20','eng','I have a pineapple here.','writer'],['30','eng','I eat an orange every day.','writer'],['40','eng','I have a banana here.','writer']]
        pairs=select_pairs(chinese,links,english,{'apple','pine','orange','banana'}, {})
        self.assertEqual(set(pairs),{'apple'})
        self.assertEqual(pairs['apple'][4:7],('我每天吃一个苹果。','1','translator'))

    def test_preserves_the_existing_sentence_if_it_has_its_own_translation(self):
        pairs=select_pairs([['1','cmn','我每天吃苹果。','t']], [['1','10'],['1','11']],
            [['10','eng','I eat an apple every day.','w'],['11','eng','I have an apple.','w']], {'apple'}, {'apple':'I eat an apple every day.'})
        self.assertEqual(pairs['apple'][1],'I eat an apple every day.')
