"""Fetch licensed pronunciation/examples, export repeatable SQL, optionally apply it.

Only words already present in published books are enriched. Personal content and learning
history are never modified. No paid API, generated examples, or runtime file database.
"""
from __future__ import annotations
import argparse, bz2, csv, hashlib, io, json, os, re, sys
from datetime import datetime, timezone
from pathlib import Path
import requests

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from modules.fluxword.scripts.vocabulary_source import normalize_word, sql_literal
ECDICT_COMMIT='39cfb9672c0906b63569e0453c2e6abfb9ab182a'
ECDICT_URL=f'https://raw.githubusercontent.com/skywind3000/ECDICT/{ECDICT_COMMIT}/ecdict.csv'
EXAMPLES_URL='https://downloads.tatoeba.org/exports/per_language/eng/eng_sentences_CC0.tsv.bz2'

def download(url: str, target: Path) -> bytes:
    if not target.exists():
        response=requests.get(url,timeout=(15,120)); response.raise_for_status()
        target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes(response.content)
    return target.read_bytes()

def select_examples(raw: bytes, words: set[str]) -> dict[str,tuple[str,str]]:
    """Exact whole-word matching; retain a concise, complete source sentence per word."""
    examples={}
    for row in csv.reader(io.StringIO(bz2.decompress(raw).decode('utf-8')),delimiter='\t',quoting=csv.QUOTE_NONE):
        if len(row)<3 or row[1]!='eng' or not row[0].isdigit(): continue
        sentence=row[2].strip()
        tokens=re.findall(r"[a-z]+(?:['-][a-z]+)*",sentence.lower())
        if not 5<=len(tokens)<=18 or len(sentence)>180 or '\0' in sentence or sentence[-1:] not in '.?!': continue
        # Exclude fragmented/quoted dialogue; examples are corpus usage, not sense annotations.
        if '"' in sentence or '\n' in sentence: continue
        for word in set(tokens)&words:
            previous=examples.get(word)
            if previous is None or (len(sentence),int(row[0]))<(len(previous[0]),int(previous[1])):
                examples[word]=(sentence,row[0])
    return examples

def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    from server.config import load_env_file
    load_env_file()
    import psycopg
    url=os.environ.get('DATA_IMPORT_DATABASE_URL') or os.environ.get('DLT_DATABASE_URL')
    if not url: raise SystemExit('Configure DATA_IMPORT_DATABASE_URL or DLT_DATABASE_URL')
    with psycopg.connect(url) as db:
        words={r[0] for r in db.execute('''SELECT DISTINCT w.normalized_word FROM fluxword_dictionary_words w
          JOIN fluxword_vocabulary_book_words bw ON bw.word_id=w.id
          JOIN fluxword_vocabulary_books b ON b.id=bw.book_id WHERE b.status='published' ''')}
    cache=ROOT/'data/imports/sources'
    dictionary=download(ECDICT_URL,cache/f'ecdict-{ECDICT_COMMIT}.csv')
    license_data=download(f'https://raw.githubusercontent.com/skywind3000/ECDICT/{ECDICT_COMMIT}/LICENSE',cache/f'ecdict-{ECDICT_COMMIT}-LICENSE.txt')
    if b'MIT License' not in license_data: raise SystemExit('Unexpected dictionary license; inspect before importing')
    # Each Tatoeba export snapshot is pinned by its content hash in the report and SQL source record.
    examples_raw=download(EXAMPLES_URL,cache/'eng_sentences_CC0.tsv.bz2')
    examples=select_examples(examples_raw,words)
    phonetics={}
    for row in csv.DictReader(io.StringIO(dictionary.decode('utf-8-sig'))):
        word=normalize_word(row['word']); value=row.get('phonetic','').strip()
        if word in words and value and len(value)<=255: phonetics[word]=value
    rows=[]
    for word in sorted(words):
        example,identifier=examples.get(word,(None,None))
        if word in phonetics or example:
            rows.append((word,phonetics.get(word),example,f'Tatoeba #{identifier} · CC0 1.0 · https://tatoeba.org/en/sentences/show/{identifier}' if identifier else None))
    d_hash=hashlib.sha256(dictionary).hexdigest(); e_hash=hashlib.sha256(examples_raw).hexdigest()
    lines=['-- Licensed dictionary enrichment. Apply 008 first. Safe to rerun; fills missing public fields only.','BEGIN;',
      'CREATE TEMP TABLE fluxword_enrichment_stage(normalized_word text,phonetic text,example text,example_source text) ON COMMIT DROP;']
    for offset in range(0,len(rows),500):
        lines.append('INSERT INTO fluxword_enrichment_stage VALUES\n'+',\n'.join('('+','.join(sql_literal(v) for v in row)+')' for row in rows[offset:offset+500])+';')
    for repository,version,license_name,file_name,digest in [('skywind3000/ECDICT',ECDICT_COMMIT,'MIT',ECDICT_URL,d_hash),('Tatoeba English CC0',e_hash,'CC0-1.0',EXAMPLES_URL,e_hash)]:
        lines.append('INSERT INTO fluxword_dictionary_sources(repository,version,license,file_name,file_sha256) VALUES ('+','.join(sql_literal(v) for v in [repository,version,license_name,file_name,digest])+') ON CONFLICT(repository,version,file_sha256) DO NOTHING;')
    lines.extend([f'''UPDATE fluxword_dictionary_words w SET
      phonetic=COALESCE(NULLIF(w.phonetic,''),s.phonetic),
      phonetic_source=CASE WHEN NULLIF(w.phonetic,'') IS NULL AND s.phonetic IS NOT NULL THEN 'ECDICT · MIT · {ECDICT_COMMIT}' ELSE w.phonetic_source END,
      example=COALESCE(NULLIF(w.example,''),s.example),
      example_source=CASE WHEN NULLIF(w.example,'') IS NULL THEN s.example_source ELSE w.example_source END
      FROM fluxword_enrichment_stage s WHERE w.normalized_word=s.normalized_word
      AND ((NULLIF(w.phonetic,'') IS NULL AND s.phonetic IS NOT NULL) OR (NULLIF(w.example,'') IS NULL AND s.example IS NOT NULL));''','COMMIT;'])
    sql='\n'.join(lines)+'\n'; target=ROOT/'deploy/sql/009_seed_fluxword_details.sql';target.write_text(sql,'utf-8')
    report={'verified_at':datetime.now(timezone.utc).isoformat(),'words':len(words),'phonetics':len(phonetics),'examples':len(examples),'dictionary_commit':ECDICT_COMMIT,
      'dictionary_sha256':d_hash,'examples_sha256':e_hash,'example_license':'CC0-1.0','selection':'exact token; 5–18 words; shortest complete sentence; not sense-disambiguated','applied':False}
    if args.apply:
        with psycopg.connect(url,autocommit=True) as db:
            db.execute((ROOT/'deploy/sql/008_fluxword_learning_details.sql').read_text('utf-8'),prepare=False)
            db.execute(sql,prepare=False)
        report['applied']=True
    (ROOT/'data/imports/FLUXWORD-ENRICHMENT-REPORT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__': main()
