"""Apply additive migration 018 and verify existing FluxWord data is unchanged."""
import hashlib
import json
import os
import sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))

def main():
    from server.config import load_env_file
    import psycopg
    from psycopg import sql
    load_env_file()
    url=os.environ.get('DATA_IMPORT_DATABASE_URL') or os.environ.get('DLT_DATABASE_URL')
    statement=(ROOT/'deploy/sql/018_fluxword_learning_tools.sql').read_text('utf-8')
    tables=['fluxword_users','fluxword_dictionary_words','fluxword_user_learning_progress','fluxword_user_books','fluxword_user_preferences','fluxword_user_practice_events']
    def checks(db):
        result={}
        for table in tables:
            result[table]=db.execute(sql.SQL("SELECT count(*),md5(COALESCE(string_agg(h,'' ORDER BY h),'')) FROM (SELECT md5((to_jsonb(t)-'speech_provider')::text) h FROM public.{} t) rows").format(sql.Identifier(table))).fetchone()
        return result
    with psycopg.connect(url,autocommit=True) as db:
        before=checks(db)
        db.execute(statement,prepare=False)
        after=checks(db)
        if before!=after:raise RuntimeError('Existing FluxWord content changed; inspect migration results')
        db.execute(statement,prepare=False)
        if checks(db)!=before:raise RuntimeError('Migration replay changed existing data')
    report={'applied':True,'replayed':True,'existing_data_unchanged':True,'verified_at':datetime.now(timezone.utc).isoformat(),'migration_sha256':hashlib.sha256(statement.encode()).hexdigest(),'tables':{name:{'rows':row[0],'checksum':row[1]} for name,row in before.items()}}
    report_path=ROOT/'data/imports/FLUXWORD-LEARNING-TOOLS-VALIDATION.json'
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf-8')
    print('Migration 018 applied and replayed; existing accounts, progress, preferences, subscriptions, vocabulary and practice history unchanged.')
if __name__=='__main__':
    try:main()
    except Exception:
        print('Migration verification failed; check database connection and the validation script.',file=sys.stderr)
        raise SystemExit(1)
