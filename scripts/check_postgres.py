"""Run PostgreSQL integration checks in disposable schemas; never write public fixtures."""
import argparse
import os
import subprocess
import shutil
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dlt.config import load_env_file
from scripts.release_manifest import SCHEMA_SQL


def check_java(url, maven, env):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict

    config = conninfo_to_dict(url)
    schema = 'dlt_test_java_' + uuid.uuid4().hex
    db_name = config.get('dbname', 'susoul')
    host = config.get('host', 'localhost')
    port = config.get('port', '5432')
    java_env = {
        **env,
        'SPRING_DATASOURCE_URL': f"jdbc:postgresql://{host}:{port}/{db_name}?currentSchema={schema}",
        'SPRING_DATASOURCE_USERNAME': config.get('user', ''),
        'SPRING_DATASOURCE_PASSWORD': config.get('password', ''),
    }
    with psycopg.connect(url, autocommit=True) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        with psycopg.connect(url, autocommit=True) as db:
            db.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
            for name in SCHEMA_SQL:
                script = (ROOT / 'deploy/sql' / name).read_text('utf-8')
                db.execute(script.replace('public.', schema + '.'), prepare=False)
        return subprocess.call([shutil.which(maven) or maven, '-q', 'test'],
                               env=java_env, cwd=ROOT / 'integrations/fluxword/backend')
    finally:
        with psycopg.connect(url, autocommit=True) as db:
            db.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--java', action='store_true', help='Run the Java integration tests')
    modes.add_argument('--all', action='store_true', help='Run Python, Node and Java checks')
    parser.add_argument('--maven', default='mvn')
    args = parser.parse_args()
    if not os.environ.get('DLT_TEST_DATABASE_URL'):
        load_env_file()
    url = os.environ.get('DLT_TEST_DATABASE_URL') or os.environ.get('DLT_DATABASE_URL')
    if not url:
        raise SystemExit('Set DLT_TEST_DATABASE_URL or DLT_DATABASE_URL')
    env = {**os.environ, 'DLT_TEST_DATABASE_URL': url, 'DLT_DATABASE_URL': ''}
    if not args.java:
        result = subprocess.call([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-q'],
                                 env=env, cwd=ROOT)
        if result or not args.all:
            return result
        tests = sorted(str(path) for path in (ROOT / 'tests').glob('test_*.js'))
        result = subprocess.call(['node', '--test', *tests], env=env, cwd=ROOT)
        if result:
            return result
    return check_java(url, args.maven, env)


if __name__ == '__main__':
    raise SystemExit(main())
