"""Import directly linked English/Chinese Tatoeba examples with author attribution.

No paid translation API. Snapshots are cached and hashed. Existing reviewed examples
and personal progress are preserved; auto-picked examples may gain a bilingual pair.
"""
from __future__ import annotations
import argparse
import bz2
import csv
import hashlib
import io
import json
import os
import re
import sys
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from modules.fluxword.scripts.enrich_fluxword import download, select_examples, EXAMPLES_URL
from modules.fluxword.scripts.vocabulary_source import sql_literal

FILES = ('cmn_sentences_detailed.tsv.bz2', 'cmn-eng_links.tsv.bz2', 'eng_sentences_detailed.tsv.bz2')


def rows(path):
    with bz2.open(path, 'rt', encoding='utf-8') as stream:
        yield from csv.reader(stream, delimiter='\t', quoting=csv.QUOTE_NONE)


def select_pairs(chinese, links, english, words, current):
    chinese = {r[0]: r for r in chinese if len(r) >= 4 and r[1] == 'cmn'
               and r[0].isdigit() and r[3] not in ('', r'\N') and 3 <= len(r[2]) <= 140
               and re.search(r'[\u4e00-\u9fff]', r[2]) and '\x00' not in r[2]}
    linked = {}
    for row in links:
        if len(row) == 2 and row[0] in chinese and row[1].isdigit():
            previous = linked.get(row[1])
            candidate = chinese[row[0]]
            if previous is None or (len(candidate[2]), int(candidate[0])) < (len(previous[2]), int(previous[0])):
                linked[row[1]] = candidate
    selected = {}
    for row in english:
        if len(row) < 4 or row[1] != 'eng' or row[0] not in linked or row[3] in ('', r'\N'):
            continue
        sentence = row[2].strip()
        tokens = re.findall(r"[a-z]+(?:['-][a-z]+)*", sentence.lower())
        if not 4 <= len(tokens) <= 18 or len(sentence) > 180 or '\x00' in sentence or sentence[-1:] not in '.?!':
            continue
        if '"' in sentence or '\n' in sentence:
            continue
        translation = linked[row[0]]
        for word in set(tokens) & words:
            # Preserve current English whenever its own direct translation is available.
            score = (sentence != current.get(word), len(sentence), int(row[0]))
            previous = selected.get(word)
            if previous is None or score < previous[0]:
                selected[word] = (score, sentence, row[0], row[3], translation[2], translation[0], translation[3])
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    from server.config import load_env_file
    load_env_file()
    import psycopg
    url = os.environ.get('DATA_IMPORT_DATABASE_URL') or os.environ.get('DLT_DATABASE_URL')
    with psycopg.connect(url) as db:
        existing = list(db.execute('''SELECT DISTINCT w.normalized_word,w.example,w.example_source
            FROM fluxword_dictionary_words w JOIN fluxword_vocabulary_book_words bw ON bw.word_id=w.id
            JOIN fluxword_vocabulary_books b ON b.id=bw.book_id WHERE b.status='published' ORDER BY w.normalized_word '''))
    cache = ROOT / 'data/imports/sources'
    sources = []
    for name in FILES:
        language = 'eng' if name.startswith('eng_') else 'cmn'
        source = f'https://downloads.tatoeba.org/exports/per_language/{language}/{name}'
        raw = download(source, cache / name)
        sources.append((source, hashlib.sha256(raw).hexdigest()))
    pairs = select_pairs(rows(cache / FILES[0]), rows(cache / FILES[1]), rows(cache / FILES[2]),
                         {r[0] for r in existing}, {r[0]: r[1] for r in existing})
    legacy = select_examples(download(EXAMPLES_URL, cache / 'eng_sentences_CC0.tsv.bz2'), {r[0] for r in existing})
    # Only replace examples originating from the prior automatic CC0 import. SQL
    # compares the exact prior sentence/source too, preserving later manual edits.
    updates = []
    for word, example, source in existing:
        if word not in pairs or (example and not (source or '').startswith('Tatoeba #')):
            continue
        _, sentence, en_id, en_author, translation, zh_id, zh_author = pairs[word]
        if example and example != sentence and example != legacy.get(word, (None,))[0]:
            continue
        credit = lambda identifier, author: f'Tatoeba #{identifier} · {author} · CC BY 2.0 FR · https://tatoeba.org/en/sentences/show/{identifier}'
        legacy_example, legacy_id = legacy.get(word, (None,None))
        legacy_source = f'Tatoeba #{legacy_id} · CC0 1.0 · https://tatoeba.org/en/sentences/show/{legacy_id}' if legacy_id else None
        updates.append((word, example, source, sentence, credit(en_id, en_author), translation, credit(zh_id, zh_author), legacy_example, legacy_source))
    lines = ['-- Apply 010 first. English/Chinese pairs are directly linked; attribution retained.', 'BEGIN;',
             'CREATE TEMP TABLE fluxword_translation_stage(word text,old_example text,old_source text,example text,example_source text,translation text,translation_source text,legacy_example text,legacy_source text) ON COMMIT DROP;']
    for offset in range(0, len(updates), 300):
        lines.append('INSERT INTO fluxword_translation_stage VALUES\n' + ',\n'.join(
            '(' + ','.join(sql_literal(value) for value in item) + ')' for item in updates[offset:offset+300]) + ';')
    for source, digest in sources:
        values = ['Tatoeba English-Chinese linked pairs', digest, 'CC-BY-2.0-FR', source, digest]
        lines.append('INSERT INTO fluxword_dictionary_sources(repository,version,license,file_name,file_sha256) VALUES (' +
                     ','.join(sql_literal(value) for value in values) + ') ON CONFLICT(repository,version,file_sha256) DO NOTHING;')
    lines += ['''UPDATE fluxword_dictionary_words w SET example=s.example,example_source=s.example_source,
        example_translation=s.translation,example_translation_source=s.translation_source
        FROM fluxword_translation_stage s WHERE w.normalized_word=s.word
        AND ((w.example IS NOT DISTINCT FROM s.old_example AND w.example_source IS NOT DISTINCT FROM s.old_source)
          OR (w.example IS NOT DISTINCT FROM s.legacy_example AND w.example_source IS NOT DISTINCT FROM s.legacy_source))
        AND NULLIF(w.example_translation,'') IS NULL;''', 'COMMIT;']
    statement = '\n'.join(lines) + '\n'
    (ROOT / 'deploy/sql/011_seed_fluxword_translations.sql').write_text(statement, 'utf-8')
    report = {'verified_at': datetime.now(timezone.utc).isoformat(), 'paired_words': len(updates),
              'license': 'CC-BY-2.0-FR', 'sources': sources, 'direct_translation_links_only': True, 'applied': False}
    if args.apply:
        with psycopg.connect(url, autocommit=True) as db:
            db.execute((ROOT / 'deploy/sql/010_fluxword_example_translations.sql').read_text('utf-8'), prepare=False)
            db.execute(statement, prepare=False)
            report['coverage'] = dict(zip(['words', 'examples', 'translations'], db.execute(
                "SELECT count(*),count(NULLIF(example,'')),count(NULLIF(example_translation,'')) FROM fluxword_dictionary_words WHERE source_id IN (SELECT id FROM fluxword_dictionary_sources WHERE repository != 'user-entry')").fetchone()))
        report['applied'] = True
    (ROOT / 'data/imports/FLUXWORD-TRANSLATIONS-REPORT.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', 'utf-8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
