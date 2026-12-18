import unittest

from modules.fluxword.scripts.vocabulary_source import normalize_word, parse_book, sql_literal


class WordImportTests(unittest.TestCase):
    def test_same_word_keeps_all_meanings_without_merging_distinct_punctuation(self):
        entries, audit = parse_book([
            {"word": " May ", "translations": [{"translation": "五月", "type": "n"}]},
            {"word": "may", "translations": [{"translation": "可能", "type": "v"}]},
            {"word": "co-op", "translations": [{"translation": "合作社"}]},
            {"word": "coop", "translations": [{"translation": "笼子"}]},
        ])
        self.assertEqual(len(entries), 3)
        self.assertIn("五月", entries[0]["meaning_zh"])
        self.assertIn("可能", entries[0]["meaning_zh"])
        self.assertEqual(entries[0]["sort_order"], 1)
        self.assertEqual(audit["duplicate_rows"], 1)

    def test_missing_meanings_are_reported_instead_of_invented(self):
        words, audit = parse_book([{"word": "unknown", "translations": []}, {"translations": []}])
        self.assertEqual(words, [])
        self.assertEqual(audit["rejected_count"], 2)

    def test_unicode_normalization_keeps_accents_and_apostrophes(self):
        self.assertEqual(normalize_word(" Cafe\u0301 "), "café")
        self.assertNotEqual(normalize_word("café"), normalize_word("cafe"))
        self.assertEqual(normalize_word("  don't   give up  "), "don't give up")

    def test_sql_text_preserves_quotes_backslashes_and_original_json(self):
        self.assertEqual(sql_literal("don't\\change"), "'don''t\\change'")
        body = '{"word": "don\'t", "meaning": "不要"}'
        self.assertEqual(sql_literal(body), "'" + body.replace("'", "''") + "'")
        with self.assertRaises(ValueError):
            sql_literal("bad\0value")


if __name__ == "__main__":
    unittest.main()
