"""Real PostgreSQL integration fixtures: isolated schemas only, never public writes."""
import os
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]


class PostgresTestCase(unittest.TestCase):
    def setUp(self):
        url = os.environ.get("DLT_TEST_DATABASE_URL")
        if not url:
            self.skipTest("Set DLT_TEST_DATABASE_URL to run isolated PostgreSQL integration tests")
        self.schema = "dlt_test_" + uuid.uuid4().hex
        self.url = url
        self.env = patch.dict(os.environ, {"DLT_DATABASE_URL":url,"DLT_DATABASE_SCHEMA":self.schema})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.drop_schema)
        with psycopg.connect(url, autocommit=True) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
            for name in ("002_fluxword_tables.sql", "003_dlt_tables.sql", "006_postgres_cutover.sql"):
                ddl=(ROOT / "deploy/sql" / name).read_text("utf-8").replace("public.",self.schema+".")
                db.execute(ddl,prepare=False)

    def drop_schema(self):
        from server.database import close_pools
        close_pools()
        if not self.schema.startswith("dlt_test_"):
            raise ValueError("Refusing to drop non-test schema")
        with psycopg.connect(self.url,autocommit=True) as db:
            db.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))
