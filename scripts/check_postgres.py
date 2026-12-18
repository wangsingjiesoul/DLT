"""Run PostgreSQL integration checks in disposable schemas; never write public fixtures."""
import argparse
import os
import subprocess
import shutil
import sys
import uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--java',action='store_true')
    parser.add_argument('--maven',default='mvn')
    args=parser.parse_args()
    import main as app
    app.load_env_file()
    url=os.environ.get('DLT_TEST_DATABASE_URL') or os.environ.get('DLT_DATABASE_URL')
    if not url: raise SystemExit('Set DLT_TEST_DATABASE_URL or DLT_DATABASE_URL')
    env={**os.environ,'DLT_TEST_DATABASE_URL':url,'DLT_DATABASE_URL':''}
    if not args.java:
        return subprocess.call([sys.executable,'-m','unittest','discover','-s','tests','-q'],env=env,cwd=ROOT)
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict
    schema='dlt_test_java_'+uuid.uuid4().hex
    config=conninfo_to_dict(url)
    with psycopg.connect(url,autocommit=True) as db:
        db.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        for name in ('002_fluxword_tables.sql','003_dlt_tables.sql','006_postgres_cutover.sql','008_fluxword_learning_details.sql','010_fluxword_example_translations.sql','012_fluxword_morphology.sql','014_fluxword_spelling_shortcut.sql','015_fluxword_practice_events.sql','017_fluxword_custom_shortcuts.sql','018_fluxword_learning_tools.sql','019_fluxword_independent_review.sql'):
            db.execute((ROOT/'deploy/sql'/name).read_text('utf-8').replace('public.',schema+'.'),prepare=False)
    try:
        env.update({'SPRING_DATASOURCE_URL':f"jdbc:postgresql://{config.get('host','localhost')}:{config.get('port','5432')}/{config.get('dbname','susoul')}?currentSchema={schema}",
                    'SPRING_DATASOURCE_USERNAME':config.get('user',''),
                    'SPRING_DATASOURCE_PASSWORD':config.get('password','')})
        return subprocess.call([shutil.which(args.maven) or args.maven,'-q','test'],env=env,cwd=ROOT/'integrations/fluxword/backend')
    finally:
        with psycopg.connect(url,autocommit=True) as db:
            db.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))

if __name__=='__main__':
    raise SystemExit(main())
