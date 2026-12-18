"""Shared PostgreSQL connection pools and schema selection."""
from __future__ import annotations

import os
import re
from contextlib import contextmanager

from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from threading import Lock

_pools = {}
_pool_lock = Lock()


def close_pools():
    with _pool_lock:
        pools=list(_pools.values());_pools.clear()
    for pool in pools: pool.close()


@contextmanager
def connection(*, autocommit=False):
    url = os.environ.get("DLT_DATABASE_URL", "").strip()
    schema = os.environ.get("DLT_DATABASE_SCHEMA", "public")
    if not url:
        raise RuntimeError("请配置 DLT_DATABASE_URL；业务数据仅使用 PostgreSQL")
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema):
        raise ValueError("Invalid database schema")
    key=(url,schema,autocommit)
    with _pool_lock:
        pool=_pools.get(key)
        if pool is None:
            def configure(db):
                db.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
                db.execute("SET statement_timeout TO '10s'")
                db.execute("SET lock_timeout TO '3s'")
                if not autocommit: db.commit()
            pool=ConnectionPool(url,min_size=0,max_size=4,timeout=8,max_waiting=8,
                kwargs={"connect_timeout":5,"row_factory":dict_row,"autocommit":autocommit},
                configure=configure,open=True)
            _pools[key]=pool
    with pool.connection() as db:
        yield db
