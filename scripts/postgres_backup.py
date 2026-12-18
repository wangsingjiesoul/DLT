"""Create a PostgreSQL custom-format backup and verify it in a disposable database.

Connection strings are read from environment, never passed on process command lines.
No production database is restored into and no existing database is dropped.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def pg_env(url: str) -> dict[str, str]:
    from psycopg.conninfo import conninfo_to_dict
    config = conninfo_to_dict(url)
    result = {k: v for k, v in os.environ.items() if not k.startswith('PG')}
    for key, value in config.items():
        result['PG' + {'dbname': 'DATABASE', 'user': 'USER', 'password': 'PASSWORD', 'host': 'HOST', 'port': 'PORT',
                      'sslmode': 'SSLMODE', 'sslrootcert': 'SSLROOTCERT', 'connect_timeout': 'CONNECT_TIMEOUT',
                      'options': 'OPTIONS'}.get(key, key.upper())] = str(value)
    result['PGCONNECT_TIMEOUT'] = '10'
    return result


def pg_tool(name: str) -> str:
    directory = os.environ.get('POSTGRES_BIN', '')
    path = Path(directory) / (name + ('.exe' if os.name == 'nt' else ''))
    found = str(path) if directory and path.is_file() else shutil.which(name)
    if not found:
        raise RuntimeError(f'Install PostgreSQL client tools or set POSTGRES_BIN ({name})')
    return found


def run_pg(name: str, arguments: list[str], url: str, *, capture=False):
    result = subprocess.run([pg_tool(name), *arguments], env=pg_env(url), stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                            stderr=subprocess.PIPE, timeout=600)
    if result.returncode:
        # Driver/provider errors can contain DSNs; report a fixed error without raw stderr.
        raise RuntimeError(f'{name} failed (exit {result.returncode}); check database permissions and client version')
    return result.stdout if capture else None


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def create_backup(url: str, directory: Path) -> Path:
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != 'nt':
        directory.chmod(0o700)
    target = directory / ('database-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8] + '.dump')
    partial = target.with_suffix('.partial')
    try:
        run_pg('pg_dump', ['--format=custom', '--no-owner', '--no-acl', '--exclude-schema=dlt_test_*', '--file', str(partial)], url)
        if not partial.is_file() or partial.stat().st_size < 5:
            raise RuntimeError('Backup is empty')
        with partial.open('rb') as header:
            if header.read(5) != b'PGDMP':
                raise RuntimeError('Backup is not a PostgreSQL custom archive')
        run_pg('pg_restore', ['--list', str(partial)], url, capture=True)
        partial.chmod(0o600)
        partial.replace(target)
        manifest = target.with_suffix('.manifest.json')
        manifest.write_text(json.dumps({'version': 1, 'file': target.name, 'sha256': digest(target), 'bytes': target.stat().st_size,
            'created_at': datetime.now(timezone.utc).isoformat(), 'archive_checked': True, 'restore_verified': False}, indent=2) + '\n', 'utf-8')
        manifest.chmod(0o600)
        return target
    finally:
        partial.unlink(missing_ok=True)


def verify_backup(path: Path, source_url: str, admin_url: str | None = None) -> dict:
    """Create a uniquely named database, restore there, and drop only our created DB."""
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    path = path.resolve()
    manifest_path = path.with_suffix('.manifest.json')
    manifest = json.loads(manifest_path.read_text('utf-8'))
    if manifest.get('file') != path.name or manifest.get('sha256') != digest(path):
        raise ValueError('Backup integrity verification failed')
    name = 'dlt_restore_verify_' + uuid.uuid4().hex
    admin_url = admin_url or os.environ.get('DLT_BACKUP_VERIFY_DATABASE_URL') or source_url
    config = conninfo_to_dict(admin_url)
    target_url = make_conninfo(**{**config, 'dbname': name})
    created = False
    try:
        with psycopg.connect(admin_url, autocommit=True, connect_timeout=10) as db:
            db.execute(sql.SQL('CREATE DATABASE {} TEMPLATE template0').format(sql.Identifier(name)))
            created = True
        run_pg('pg_restore', ['--dbname', name, '--no-owner', '--no-acl', '--exit-on-error', str(path)], target_url)
        with psycopg.connect(target_url, connect_timeout=10) as db:
            tables = db.execute("SELECT schemaname,tablename FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema') ORDER BY schemaname,tablename").fetchall()
            counts = {}
            for schema, table in tables:
                counts[schema + '.' + table] = db.execute(sql.SQL('SELECT count(*) FROM {}.{}').format(sql.Identifier(schema), sql.Identifier(table))).fetchone()[0]
            if not counts:
                raise RuntimeError('Restored database contains no application tables')
        manifest.update(restore_verified=True, verified_at=datetime.now(timezone.utc).isoformat(), restored_table_counts=counts)
        manifest_path.write_text(json.dumps(manifest, indent=2) + '\n', 'utf-8')
        return manifest
    finally:
        if created:
            if not name.startswith('dlt_restore_verify_') or name == config.get('dbname'):
                raise RuntimeError('Invalid restore verification target')
            with psycopg.connect(admin_url, autocommit=True, connect_timeout=10) as db:
                db.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=ROOT.parent / 'DLT-backups')
    parser.add_argument('--verify', action='store_true', help='Restore into a newly created disposable database; requires CREATEDB')
    parser.add_argument('--verify-existing', type=Path)
    args = parser.parse_args()
    from server.config import load_env_file
    load_env_file()
    url = os.environ.get('DATA_IMPORT_DATABASE_URL') or os.environ.get('DLT_DATABASE_URL')
    if not url:
        raise RuntimeError('Configure DATA_IMPORT_DATABASE_URL or DLT_DATABASE_URL')
    path = args.verify_existing or create_backup(url, args.directory)
    if args.verify or args.verify_existing:
        report = verify_backup(path, url)
        print(json.dumps({'backup': str(path), 'restore_verified': report['restore_verified'], 'tables': len(report['restored_table_counts'])}))
    else:
        print(json.dumps({'backup': str(path), 'archive_checked': True, 'restore_verified': False}))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
    except Exception:
        print('Backup or isolated restore failed; source database was not restored into. Check service credentials and permissions.', file=sys.stderr)
        raise SystemExit(1)
