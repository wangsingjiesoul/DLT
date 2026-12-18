"""Fill missing examples using cached, attributed direct Tatoeba pairs, including phrases.

Preserve reviewed/public translations and all personal data. No fabricated morphology.
Run without --apply to prepare the exact additive SQL and coverage report first.
"""
from __future__ import annotations
import argparse,hashlib,json,os,re,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from modules.fluxword.scripts.enrich_fluxword_translations import rows,FILES
from modules.fluxword.scripts.enrich_fluxword import select_examples
from modules.fluxword.scripts.vocabulary_source import sql_literal

# Reviewed exclusions: a word list, a slogan with little usage context, and a mismatched translation.
EXCLUDED_SENTENCE_IDS={'2206706','7865536','12244748'}

def tokens(text):
    return re.findall(r"[a-z]+(?:['-][a-z]+)*",text.lower())

def select_additional_pairs(chinese,links,english,words,current):
    chinese={r[0]:r for r in chinese if len(r)>=4 and r[1]=='cmn' and r[0].isdigit() and r[3] not in ('',r'\N')
        and 3<=len(r[2])<=140 and re.search(r'[\u4e00-\u9fff]',r[2]) and '\x00' not in r[2]}
    linked={}
    for row in links:
        if len(row)==2 and row[0] in chinese and row[1].isdigit():
            candidate=chinese[row[0]];previous=linked.get(row[1])
            if previous is None or (len(candidate[2]),int(candidate[0]))<(len(previous[2]),int(previous[0])):linked[row[1]]=candidate
    index={}
    for word in words:
        parts=tokens(word)
        if parts and ' '.join(parts)==word.lower():index.setdefault(parts[0],[]).append((word,parts))
    selected={}
    for row in english:
        if len(row)<4 or row[1]!='eng' or row[0] not in linked or row[0] in EXCLUDED_SENTENCE_IDS or row[3] in ('',r'\N'):continue
        sentence=row[2].strip();parts=tokens(sentence)
        if not 3<=len(parts)<=18 or len(sentence)>180 or '\x00' in sentence or sentence[-1:] not in '.?!' or '"' in sentence:continue
        # Consecutive tokens must also be contiguous in the source: punctuation cannot join a phrase.
        for i,token in enumerate(parts):
            for word,phrase in index.get(token,[]):
                if parts[i:i+len(phrase)]!=phrase or not re.search(r"(?<![a-z'-])"+re.escape(word)+r"(?![a-z'-])",sentence,re.I):continue
                score=(sentence!=current.get(word),len(sentence),int(row[0]))
                previous=selected.get(word);zh=linked[row[0]]
                if previous is None or score<previous[0]:selected[word]=(score,sentence,row[0],row[3],zh[2],zh[0],zh[3])
    return selected

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    from server.config import load_env_file
    load_env_file()
    import psycopg
    url=os.environ.get('DATA_IMPORT_DATABASE_URL') or os.environ.get('DLT_DATABASE_URL')
    with psycopg.connect(url) as db:
        existing=list(db.execute("""SELECT DISTINCT w.normalized_word,w.example,w.example_source,w.example_translation
          FROM fluxword_dictionary_words w JOIN fluxword_vocabulary_book_words bw ON bw.word_id=w.id
          JOIN fluxword_vocabulary_books b ON b.id=bw.book_id WHERE b.status='published' ORDER BY w.normalized_word"""))
    cache=ROOT/'data/imports/sources';missing={r[0] for r in existing if not r[3]}
    pairs=select_additional_pairs(rows(cache/FILES[0]),rows(cache/FILES[1]),rows(cache/FILES[2]),missing,{r[0]:r[1] for r in existing})
    # Only the old known automatic sentence is eligible for replacement; manually changed examples stay intact.
    legacy=select_examples((cache/'eng_sentences_CC0.tsv.bz2').read_bytes(),missing)
    updates=[]
    credit=lambda identifier,author:f'Tatoeba #{identifier} · {author} · CC BY 2.0 FR · https://tatoeba.org/en/sentences/show/{identifier}'
    for word,example,source,translation in existing:
        if translation or word not in pairs:continue
        _,sentence,en_id,en_author,zh,zh_id,zh_author=pairs[word]
        if example and example!=sentence and example!=legacy.get(word,(None,))[0]:continue
        if example and not (source or '').startswith('Tatoeba #'):continue
        updates.append((word,example,source,sentence,credit(en_id,en_author),zh,credit(zh_id,zh_author)))
    lines=['-- Apply 010 first. Additive direct bilingual phrase/short-sentence enrichment.','BEGIN;',
      'CREATE TEMP TABLE fluxword_additional_stage(word text,old_example text,old_source text,example text,source text,translation text,translation_source text) ON COMMIT DROP;']
    for offset in range(0,len(updates),300):
        lines.append('INSERT INTO fluxword_additional_stage VALUES\n'+',\n'.join('('+','.join(sql_literal(value) for value in row)+')' for row in updates[offset:offset+300])+';')
    sources=[]
    for name in FILES:
        digest=hashlib.sha256((cache/name).read_bytes()).hexdigest();language='eng' if name.startswith('eng_') else 'cmn'
        source=f'https://downloads.tatoeba.org/exports/per_language/{language}/{name}';sources.append({'file':name,'sha256':digest})
        lines.append('INSERT INTO fluxword_dictionary_sources(repository,version,license,file_name,file_sha256) VALUES ('+','.join(sql_literal(value) for value in ['Tatoeba English-Chinese additional pairs',digest,'CC-BY-2.0-FR',source,digest])+') ON CONFLICT(repository,version,file_sha256) DO NOTHING;')
    lines.extend(['''UPDATE fluxword_dictionary_words w SET example=s.example,example_source=s.source,
      example_translation=s.translation,example_translation_source=s.translation_source FROM fluxword_additional_stage s
      WHERE w.normalized_word=s.word AND NULLIF(w.example_translation,'') IS NULL
      AND w.example IS NOT DISTINCT FROM s.old_example AND w.example_source IS NOT DISTINCT FROM s.old_source;''','COMMIT;'])
    statement='\n'.join(lines)+'\n';(ROOT/'deploy/sql/016_seed_fluxword_additional_details.sql').write_text(statement,'utf-8')
    report={'verified_at':datetime.now(timezone.utc).isoformat(),'candidate_missing':len(missing),'additional_pairs':len(updates),'additional_phrases':sum(' ' in r[0] for r in updates),'sources':sources,'applied':False}
    if args.apply:
        with psycopg.connect(url,autocommit=True) as db:
            db.execute(statement,prepare=False)
            report['coverage']=dict(zip(['words','examples','translations','phonetics'],db.execute("""SELECT count(*),count(NULLIF(w.example,'')),count(NULLIF(w.example_translation,'')),count(NULLIF(w.phonetic,'')) FROM fluxword_dictionary_words w WHERE EXISTS (SELECT 1 FROM fluxword_vocabulary_book_words bw JOIN fluxword_vocabulary_books b ON b.id=bw.book_id WHERE bw.word_id=w.id AND b.status='published')""").fetchone()))
        report['applied']=True
    (ROOT/'data/imports/FLUXWORD-ADDITIONAL-DETAILS-REPORT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf-8')
    print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__':main()
