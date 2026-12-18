"""Build conservative, sourced morphology reference data; optionally apply SQL.

Runtime reads PostgreSQL only. Files here are reproducible import inputs/exports.
No AI service calls; reviewed or hidden records are never overwritten.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from modules.fluxword.scripts.fluxword_morphology_catalog import PREFIXES, SUFFIXES, ROOTS, ROOT_WORDS, BLOCKED, RESTRICTED
from modules.fluxword.scripts.enrich_fluxword import download
from modules.fluxword.scripts.vocabulary_source import sql_literal

COMMIT='f6cecb96a8bda785542f1c620462f0f4ca45ba86'
SOURCE=f'https://raw.githubusercontent.com/kbatsuren/MorphyNet/{COMMIT}/eng/eng.derivational.v1.tsv'
REPO='https://github.com/kbatsuren/MorphyNet'
LICENSE='CC BY-SA 3.0'
NOTES_SOURCE='FluxWord 教学整理（中文说明）'
NOTES_URL='https://susoul.lddcc.cn/flux-word/'

def spelling(base, target, affix, kind):
    """Return a verified base surface and change; never arbitrary edit distance."""
    if kind=='prefix':
        return (base,'') if affix+base==target else None
    candidates=[(base,'')]
    if base.endswith('y') and len(base)>2 and base[-2] not in 'aeiou':
        candidates.append((base[:-1]+'i',f'{base} → {base[:-1]}i（y → i）'))
    if base.endswith('e') and not base.endswith('ee'):
        candidates.append((base[:-1],f'{base} → {base[:-1]}（去掉末尾 e）'))
    if len(base)>2 and base[-1] not in 'aeiouwxy' and base[-2] in 'aeiou' and base[-3] not in 'aeiou':
        candidates.append((base+base[-1],f'{base} → {base+base[-1]}（双写末尾辅音）'))
    return next(((surface,note) for surface,note in candidates if surface+affix==target),None)

def build(words, lines):
    morphemes={}
    def morpheme(kind, form, meaning, source=NOTES_SOURCE, url=NOTES_URL, license=LICENSE, display=None):
        key=f'{kind}:{form}'
        morphemes[key]={'key':key,'form':display or (form+'-' if kind=='prefix' else '-'+form if kind=='suffix' else form),
            'kind':kind,'meaning_zh':meaning,'source_name':source,'source_url':url,'license':license}
        return key
    for kind,definitions in [('prefix',PREFIXES),('suffix',SUFFIXES)]:
        for form,meaning in definitions.items():morpheme(kind,form,meaning)
    for form,(display,meaning) in ROOTS.items():morpheme('root',form,meaning,display=display)
    candidates=defaultdict(set)
    for line in lines:
        row=line.rstrip('\n\r').split('\t')
        if len(row)!=6:continue
        base,target,_,_,affix,kind=row
        if target in BLOCKED or base in BLOCKED or not all(re.fullmatch('[a-z]+',w) for w in (base,target,affix)):continue
        if target not in words or base not in words or not words[base] or len(base)<3 or base==target:continue
        if kind not in ('prefix','suffix') or affix not in (PREFIXES if kind=='prefix' else SUFFIXES):continue
        if (kind,affix) in RESTRICTED and target not in RESTRICTED[kind,affix]:continue
        change=spelling(base,target,affix,kind)
        if change:candidates[target].add((base,affix,kind,*change))
    # POS duplicates collapse; genuinely competing morphological parents are not guessed.
    selected={word:next(iter(edges)) for word,edges in candidates.items() if len(edges)==1}
    analyses={}
    for word,parts,note in ROOT_WORDS:
        if word not in words:continue
        assert ''.join(p[2] for p in parts)==word
        analyses[word]={'parts':[{'key':f'{kind}:{form}','surface':surface} for kind,form,surface in parts],
            'steps':[],'note_zh':note+' 这是词源助记，不代表现代英语中可自由套用的拆词规则。',
            'analysis_type':'etymological','source_name':'FluxWord 教学整理（词源助记）',
            'source_url':NOTES_URL,'license':LICENSE,'source_version':'fluxword-notes-2026-12-04'}
    def resolve(word,path=()):
        if word in analyses:return analyses[word]
        if word not in selected or word in path or len(path)>=3:return None
        base,affix,kind,surface,change=selected[word]
        parent=resolve(base,(*path,word))
        # A spelling transformation across several already split parts is ambiguous.
        if parent and not change:
            parts=[p.copy() for p in parent['parts']];steps=list(parent['steps'])
        else:
            key=morpheme('base',base,words[base],source='KyleBing/english-vocabulary（现有词基释义）',
                url='https://github.com/KyleBing/english-vocabulary',license='BSD-3-Clause')
            parts=[{'key':key,'surface':surface}];steps=[]
        piece={'key':f'{kind}:{affix}','surface':affix}
        parts=([piece]+parts) if kind=='prefix' else (parts+[piece])
        if len(parts)>8 or ''.join(p['surface'] for p in parts)!=word:return None
        steps.append({'base':base,'affix':affix+'-' if kind=='prefix' else '-'+affix,
            'result':word,'change_zh':change})
        etymological=bool(parent and not change and parent['analysis_type']=='etymological')
        result={'parts':parts,'steps':steps,
            'note_zh':('包含词源助记；' if etymological else '')+'成分含义仅供构词联想，整词释义以词典为准；同一词缀可能有多个义项。',
            'analysis_type':'etymological' if etymological else 'derivation',
            'source_name':'MorphyNet · Batsuren, Bella & Giunchiglia + FluxWord 教学整理',
            'source_url':REPO,'license':LICENSE,'source_version':COMMIT}
        analyses[word]=result
        return result
    for word in sorted(selected):resolve(word)
    used={p['key'] for a in analyses.values() for p in a['parts']}
    return {k:v for k,v in morphemes.items() if k in used},analyses

def export_sql(morphemes, analyses):
    lines=['-- 012 first. MorphyNet CC BY-SA 3.0 + FluxWord original Chinese learning notes.',
        '-- Reviewed/hidden records are preserved. No account/progress changes.', 'BEGIN;']
    fields=['key','form','kind','meaning_zh','source_name','source_url','license']
    for offset in range(0,len(morphemes),200):
        batch=list(sorted(morphemes.values(),key=lambda m:m['key']))[offset:offset+200]
        lines.append('INSERT INTO fluxword_morphemes('+','.join(fields)+') VALUES\n'+',\n'.join(
            '('+','.join(sql_literal(m[f]) for f in fields)+')' for m in batch)+
            ' ON CONFLICT(key) DO UPDATE SET '+','.join(f'{f}=excluded.{f}' for f in fields[1:])+
            ",updated_at=now() WHERE fluxword_morphemes.review_status='source_based';")
    fields=['parts','steps','note_zh','analysis_type','source_name','source_url','license','source_version']
    lines.append('CREATE TEMP TABLE fluxword_morphology_stage(word text,'+','.join(f'{f} '+('jsonb' if f in ('parts','steps') else 'text') for f in fields)+') ON COMMIT DROP;')
    for offset in range(0,len(analyses),200):
        batch=sorted(analyses.items())[offset:offset+200]
        lines.append('INSERT INTO fluxword_morphology_stage VALUES\n'+',\n'.join('('+','.join(
            sql_literal(value) for value in [word]+[json.dumps(a[f],ensure_ascii=False) if f in ('parts','steps') else a[f] for f in fields])+')' for word,a in batch)+';')
    lines.append('INSERT INTO fluxword_word_morphology(word_id,'+','.join(fields)+') SELECT w.id,'+','.join('s.'+f for f in fields)+
        ' FROM fluxword_morphology_stage s JOIN fluxword_dictionary_words w ON w.normalized_word=s.word ON CONFLICT(word_id) DO UPDATE SET '+
        ','.join(f'{f}=excluded.{f}' for f in fields)+",updated_at=now() WHERE fluxword_word_morphology.review_status='source_based';")
    lines+=['COMMIT;']
    return '\n'.join(lines)+'\n'

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    from server.config import load_env_file
    load_env_file()
    import psycopg
    url=os.environ.get('DATA_IMPORT_DATABASE_URL') or os.environ.get('DLT_DATABASE_URL')
    if not url:raise SystemExit('Configure DATA_IMPORT_DATABASE_URL or DLT_DATABASE_URL')
    with psycopg.connect(url,connect_timeout=15) as db:
        words=dict(db.execute('''SELECT DISTINCT w.normalized_word,w.meaning_zh FROM fluxword_dictionary_words w
            JOIN fluxword_vocabulary_book_words bw ON bw.word_id=w.id JOIN fluxword_vocabulary_books b ON b.id=bw.book_id
            WHERE b.status='published' '''))
    cache=ROOT/'data/imports/sources'
    raw=download(SOURCE,cache/f'morphynet-eng-{COMMIT}.tsv')
    readme=download(f'https://raw.githubusercontent.com/kbatsuren/MorphyNet/{COMMIT}/README.md',cache/f'morphynet-{COMMIT}-README.md')
    if b'https://creativecommons.org/licenses/by-sa/3.0/' not in readme:raise SystemExit('MorphyNet license requires review')
    morphemes,analyses=build(words,raw.decode('utf-8').splitlines())
    if not analyses:raise SystemExit('No morphology extracted; refusing empty seed')
    statement=export_sql(morphemes,analyses)
    (ROOT/'deploy/sql/013_seed_fluxword_morphology.sql').write_text(statement,'utf-8')
    report={'verified_at':datetime.now(timezone.utc).isoformat(),'source_url':SOURCE,'sha256':hashlib.sha256(raw).hexdigest(),
        'license':LICENSE,'total_public_words':len(words),'words_with_morphology':len(analyses),
        'morphemes_by_kind':{kind:sum(m['kind']==kind for m in morphemes.values()) for kind in ('prefix','suffix','root','base')},
        'etymological_words':sum(a['analysis_type']=='etymological' for a in analyses.values()),
        'source_based_not_individually_reviewed':True,'chinese_notes_original_fluxword':True,'applied':False}
    if args.apply:
        with psycopg.connect(url,autocommit=True,connect_timeout=15) as db:
            db.execute((ROOT/'deploy/sql/012_fluxword_morphology.sql').read_text('utf-8'),prepare=False)
            db.execute(statement,prepare=False)
            report['visible_database_words']=db.execute('SELECT count(*) FROM fluxword_morphology_details').fetchone()[0]
        report['applied']=True
    (ROOT/'data/imports/FLUXWORD-MORPHOLOGY-REPORT.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
