"""Audit PostgreSQL and optionally archive/remove verified legacy business files."""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3  # Read-only migration verification, never used by the application.
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from modules.dlt.backend.database import connection, load_draws, read_state
from modules.dlt.backend.data import write_json_atomic

BUSINESS_NAMES={'dlt.json','manual_draws.json','latest_prediction.json','ai_attempts.json',
    'automation_state.json','service_state.json','generation_gate.json','notification_events.json','divination_times.json'}


def legacy_files():
    files=set()
    for folder in ('data','runtime','integrations','modules','server'):
        for f in (ROOT/folder).rglob('*'):
            if not f.is_file() or 'target' in f.parts: continue
            if f.name in BUSINESS_NAMES or f.name.endswith(('.sqlite','.sqlite3','.sqlite3-wal','.sqlite3-shm','.mv.db','.h2.db')):
                files.add(f.resolve())
    for name in ('dlt_draws.json','fluxword_library.json'):
        f=ROOT/'data/imports'/name
        if f.exists(): files.add(f.resolve())
    for f in (ROOT/'data/imports/raw').rglob('*.json'):
        if f.name!='SOURCE.json': files.add(f.resolve())
    return sorted(files)


def audit():
    draws=load_draws()
    from modules.dlt.backend.journal import PredictionJournal
    journal=PredictionJournal(ROOT/'runtime').snapshot()
    with connection() as db:
        books=db.execute("""SELECT b.code,b.title,count(w.word_id) AS words FROM fluxword_vocabulary_books b
            LEFT JOIN fluxword_vocabulary_book_words w ON w.book_id=b.id WHERE b.status='published'
            GROUP BY b.id ORDER BY b.code""").fetchall()
        tables=('dlt_draws','dlt_predictions','dlt_prediction_evaluations','dlt_prediction_reviews',
            'dlt_ai_attempts','dlt_notification_events','dlt_notification_deliveries','dlt_runtime_state',
            'fluxword_dictionary_words','fluxword_users','fluxword_user_learning_progress','fluxword_learning_events')
        from psycopg import sql
        counts={t:db.execute(sql.SQL('SELECT count(*) AS n FROM {}').format(sql.Identifier(t))).fetchone()['n'] for t in tables}
        for table in ('dlt_predictions','dlt_prediction_evaluations','dlt_prediction_reviews'):
            if db.execute(sql.SQL("SELECT count(*) AS n FROM {} WHERE checksum<>encode(sha256(convert_to(body,'UTF8')),'hex')").format(sql.Identifier(table))).fetchone()['n']:
                raise ValueError('Journal checksum mismatch')
        db.execute('SELECT name FROM gold_hourly_settings LIMIT 0')
        db.execute('SELECT client_updated_at_ms FROM fluxword_user_learning_progress LIMIT 0')
    return {'verified_at':datetime.now(timezone.utc).isoformat(),'storage':'postgresql-only',
        'counts':counts,'latest_draw':draws[0],'books':books,'journal_records':journal['total'],
        'journal_checksums_valid':True,'remote_application_deployed':False}


def verify_legacy(files):
    current={r['issue']:r for r in load_draws()}
    attempts=read_state(Path('ai_attempts.json'))
    events=read_state(Path('notification_events.json'))
    states={name:read_state(Path(name)) for name in BUSINESS_NAMES if name.endswith('.json') and name not in {'dlt.json','manual_draws.json','ai_attempts.json','notification_events.json'}}
    for f in files:
        # This named directory is an archived 2026-10-27 test fixture, not production quota.
        if "isolated-test-artifacts-20261027" in f.parts: continue
        if f.name.endswith(('.mv.db','.h2.db')):
            raise ValueError('H2 source found: migrate accounts before cleanup')
        if f.name=='gold_hourly.sqlite3' and f.stat().st_size:
            raise ValueError('Gold hourly source found: migrate claims before cleanup')
        if f.name=='prediction_journal.sqlite3' and f.stat().st_size:
            with sqlite3.connect(f.resolve().as_uri()+'?mode=ro',uri=True) as old, connection() as db:
                for src,dst,key in [('predictions','dlt_predictions','id'),('evaluations','dlt_prediction_evaluations','prediction_id'),('reviews','dlt_prediction_reviews','state_hash')]:
                    for identity,body,checksum in old.execute(f'SELECT {key},body,checksum FROM {src}'):
                        from psycopg import sql
                        match=db.execute(sql.SQL('SELECT 1 FROM {} WHERE {}=%s AND body=%s AND checksum=%s').format(sql.Identifier(dst),sql.Identifier(key)),(identity,body,checksum)).fetchone()
                        if not match: raise ValueError('Legacy journal record missing from PostgreSQL')
        if f.suffix!='.json': continue
        if f.name in {'dlt.json','dlt_draws.json'}:
            for draw in json.loads(f.read_text('utf-8')):
                if current.get(draw['issue'])!=draw: raise ValueError('Legacy draw mismatch; manual reconciliation required')
        elif f.name=='ai_attempts.json':
            for issue,e in json.loads(f.read_text('utf-8')).items():
                if attempts.get(issue,{}).get('attempts',0)<e['attempts']: raise ValueError('Paid attempt count would be lost')
        elif f.name=='notification_events.json':
            for key,e in json.loads(f.read_text('utf-8')).items():
                saved=events.get(key,{})
                if not set(e.get('sent',[]))<=set(saved.get('sent',[])):raise ValueError('Notification sent state would be lost')
                if any(saved.get('attempts',{}).get(ch,0)<n for ch,n in e.get('attempts',{}).items()):raise ValueError('Delivery attempts would be lost')
        elif f.name in states:
            previous=json.loads(f.read_text('utf-8'))
            if previous and states[f.name]!=previous: raise ValueError('Legacy runtime state needs reconciliation: '+f.name)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cleanup-legacy',action='store_true')
    parser.add_argument('--recovery-dir',type=Path,default=ROOT.parent/'DLT-recovery')
    args=parser.parse_args()
    from server.config import load_env_file
    load_env_file()
    report=audit();files=legacy_files()
    if args.cleanup_legacy and files:
        verify_legacy(files)
        # Verify all book meanings and ordering against the imported snapshot before removing it.
        if (ROOT/'data/imports/fluxword_library.json').exists():
            library=json.loads((ROOT/'data/imports/fluxword_library.json').read_text('utf-8'))
            with connection() as db:
                for book in library['books']:
                    saved={r['normalized_word']:(r['sort_order'],r['book_meaning']) for r in db.execute("""
                        SELECT w.normalized_word,r.sort_order,r.book_meaning
                        FROM fluxword_vocabulary_book_words r JOIN fluxword_vocabulary_books b ON b.id=r.book_id
                        JOIN fluxword_dictionary_words w ON w.id=r.word_id WHERE b.code=%s
                        """,(book['code'],))}
                    if len(saved)!=len(book['entries']) or any(saved.get(w['normalized_word'])!=(w['sort_order'],w['meaning_zh']) for w in book['entries']):
                        raise ValueError('Vocabulary meanings or ordering differ')
        recovery=args.recovery_dir.resolve()
        if recovery.is_relative_to(ROOT):raise ValueError('Recovery archive must be outside project and release directories')
        recovery.mkdir(parents=True,exist_ok=True)
        target=recovery/'retired-business-storage.zip'
        if target.exists():raise ValueError('Recovery archive already exists; refusing overwrite')
        manifest={str(f.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
        with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
            for f in files:z.write(f,f.relative_to(ROOT).as_posix())
            z.writestr('RECOVERY-MANIFEST.json',json.dumps(manifest,indent=2))
        with zipfile.ZipFile(target) as z:
            assert z.testzip() is None
            for name,digest in manifest.items():
                if hashlib.sha256(z.read(name)).hexdigest()!=digest:raise ValueError('Recovery checksum failed')
        for f in files:
            if not f.is_relative_to(ROOT):raise ValueError('Cleanup path escaped workspace')
            if hashlib.sha256(f.read_bytes()).hexdigest()!=manifest[f.relative_to(ROOT).as_posix()]:raise ValueError('Source changed during cleanup')
        for f in files:f.unlink()
        report.update(legacy_files_deleted=list(manifest),recovery_archive=str(target),recovery_sha256=hashlib.sha256(target.read_bytes()).hexdigest())
    report['legacy_business_files_remaining']=[str(f.relative_to(ROOT)) for f in legacy_files()]
    # Keep the original cleanup evidence when later read-only audits are run.
    report_name = 'CUTOVER-REPORT.json' if args.cleanup_legacy else 'POSTGRES-VERIFY.json'
    if args.cleanup_legacy and not files and (ROOT/'data/imports/CUTOVER-REPORT.json').exists():
        report_name = 'POSTGRES-VERIFY.json'
    write_json_atomic(ROOT/'data/imports'/report_name,report)
    print(json.dumps(report,ensure_ascii=True,default=str))

if __name__=='__main__':
    try: main()
    except Exception as e:
        print('Cutover verification failed: '+type(e).__name__+'; '+(str(e) if isinstance(e,ValueError) else 'check database connectivity'),file=sys.stderr)
        raise SystemExit(1)
