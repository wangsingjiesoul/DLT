"""Apply/replay migration019 while verifying all existing FluxWord table content."""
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
    statement=(ROOT/'deploy/sql/019_fluxword_independent_review.sql').read_text('utf-8')
    body=statement.replace('BEGIN;','',1).rsplit('COMMIT;',1)[0]
    new_table='fluxword_user_skill_progress'
    with psycopg.connect(url,autocommit=True) as db:
        with db.transaction():
            db.execute("SET LOCAL lock_timeout='10s'")
            tables=[r[0] for r in db.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND starts_with(tablename,'fluxword_') AND tablename<>%s ORDER BY tablename",(new_table,))]
            if not tables:raise RuntimeError('FluxWord schema is missing')
            db.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.SQL(',').join(sql.Identifier('public',t) for t in tables)))
            def checks():
                return {t:db.execute(sql.SQL("SELECT count(*),md5(COALESCE(string_agg(h,'' ORDER BY h),'')) FROM (SELECT md5(to_jsonb(t)::text) h FROM public.{} t) rows").format(sql.Identifier(t))).fetchone() for t in tables}
            before=checks();db.execute(body,prepare=False)
            if checks()!=before:raise RuntimeError('Existing content changed')
            projected=db.execute('SELECT count(*) FROM public.fluxword_user_skill_progress').fetchone()[0]
            db.execute(body,prepare=False)
            if checks()!=before or db.execute('SELECT count(*) FROM public.fluxword_user_skill_progress').fetchone()[0]!=projected:raise RuntimeError('Replay changed data')
    report={'applied':True,'replayed':True,'existing_data_unchanged':True,'verified_at':datetime.now(timezone.utc).isoformat(),'migration_sha256':hashlib.sha256(statement.encode()).hexdigest(),'skill_rows':projected,'tables':{name:{'rows':r[0],'checksum':r[1]} for name,r in before.items()}}
    path=ROOT/'data/imports/FLUXWORD-INDEPENDENT-REVIEW-VALIDATION.json';path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf-8')
    print(f'Migration019 applied/replayed; {len(tables)} existing tables unchanged; {projected} skill rows seeded from actual events.')

if __name__=='__main__':
    try:main()
    except Exception:
        print('Independent review migration failed; transaction rolled back. Check database connection and schema.',file=sys.stderr)
        raise SystemExit(1)
