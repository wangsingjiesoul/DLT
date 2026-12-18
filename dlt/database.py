"""PostgreSQL business repositories. No file database fallback or implicit DDL."""
from __future__ import annotations

import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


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


def latest_draw_overview():
    """首页只查最新一期及其首版留档的最后一次核对结果。"""
    with connection() as db:
        return db.execute("""
            SELECT d.issue, to_char(d.draw_date, 'YYYY-MM-DD') AS date,
                   p.id IS NOT NULL AS archived, e.status
            FROM (SELECT issue, draw_date FROM dlt_draws ORDER BY draw_date DESC LIMIT 1) d
            LEFT JOIN dlt_predictions p ON p.target_issue=d.issue AND p.version=1
            LEFT JOIN LATERAL (
                SELECT status FROM dlt_prediction_evaluations
                WHERE prediction_id=p.id ORDER BY revision DESC LIMIT 1
            ) e ON true
        """).fetchone()


def load_draws():
    with connection() as db:
        rows = db.execute("SELECT * FROM dlt_draws ORDER BY draw_date DESC, issue DESC").fetchall()
    return [{"issue": r["issue"], "date": r["draw_date"].isoformat(),
             "front": [f"{n:02d}" for n in r["front_numbers"]],
             "back": [f"{n:02d}" for n in r["back_numbers"]]} for r in rows]


def save_draws(draws, *, manual=False):
    with connection() as db:
        with db.cursor() as cursor:
            cursor.executemany("""INSERT INTO dlt_draws(issue,draw_date,front_numbers,back_numbers,source,
                manually_entered,fetched_at) VALUES (%s,%s,%s,%s,%s,%s,clock_timestamp())
                ON CONFLICT(issue) DO UPDATE SET draw_date=excluded.draw_date,
                front_numbers=excluded.front_numbers,back_numbers=excluded.back_numbers,
                source=excluded.source,manually_entered=excluded.manually_entered,
                fetched_at=excluded.fetched_at,updated_at=clock_timestamp()
                WHERE (NOT dlt_draws.manually_entered OR excluded.manually_entered)
                AND (dlt_draws.draw_date,dlt_draws.front_numbers,dlt_draws.back_numbers,
                     dlt_draws.manually_entered) IS DISTINCT FROM
                    (excluded.draw_date,excluded.front_numbers,excluded.back_numbers,excluded.manually_entered)""",
                [(d["issue"],d["date"],list(map(int,d["front"])),list(map(int,d["back"])),
                 "manual" if manual else "500.com",manual) for d in draws])


def read_state(path):
    key = getattr(path, "stem", str(path))
    with connection() as db:
        if key == "manual_draws":
            rows = db.execute("SELECT issue FROM dlt_draws WHERE manually_entered").fetchall()
            issues = {r["issue"] for r in rows}
            return {d["issue"]: d for d in load_draws() if d["issue"] in issues}
        if key == "ai_attempts":
            return {r["based_on_issue"]: {"attempts":r["attempts"],"status":r["status"],
                "last_attempt": r["last_attempt_at"].timestamp() if r["last_attempt_at"] else 0}
                for r in db.execute("SELECT * FROM dlt_ai_attempts")}
        if key == "notification_events":
            events = {}
            for r in db.execute("SELECT DISTINCT ON(event_key) * FROM dlt_notification_events ORDER BY event_key,revision DESC"):
                event = {**r["payload"],"title":r["title"],"message":r["message"],
                         "obsolete":r["obsolete"],"attempts":{},"sent":[],"errors":{}}
                for d in db.execute("SELECT * FROM dlt_notification_deliveries WHERE event_id=%s", (r["id"],)).fetchall():
                    event["attempts"][d["channel"]] = d["attempts"]
                    if d["status"] == "sent": event["sent"].append(d["channel"])
                    if d["last_error"]: event["errors"][d["channel"]] = d["last_error"]
                if event["errors"]: event["last_error"]="通知投递失败，最多尝试三次"
                events[r["event_key"]] = event
            return events
        if key == "divination_times":
            return {"version":1,"issues":{r["state_key"].split(":",1)[1]:r["value"] for r in db.execute(
                "SELECT * FROM dlt_runtime_state WHERE state_key LIKE 'divination_time:%%'")}}
        row = db.execute("SELECT value FROM dlt_runtime_state WHERE state_key=%s",(key,)).fetchone()
        return row["value"] if row else {}


def save_state(path, value):
    key = getattr(path, "stem", str(path))
    with connection() as db:
        if key == "notification_events":
            for event_key,e in value.items():
                old = db.execute("SELECT * FROM dlt_notification_events WHERE event_key=%s ORDER BY revision DESC LIMIT 1 FOR UPDATE",(event_key,)).fetchone()
                payload = {k:v for k,v in e.items() if k not in {"attempts","sent","errors","last_error"}}
                changed = old and (old["payload"].get("prediction",{}).get("data_fingerprint") != e.get("prediction",{}).get("data_fingerprint"))
                if not old or changed:
                    if old: db.execute("UPDATE dlt_notification_events SET obsolete=true WHERE id=%s",(old["id"],))
                    event_id = db.execute("""INSERT INTO dlt_notification_events(event_key,revision,title,message,payload,obsolete)
                        VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",(event_key,old["revision"]+1 if old else 1,
                        e["title"],e["message"],Jsonb(payload),e.get("obsolete",False))).fetchone()["id"]
                else:
                    event_id=old["id"]
                    db.execute("UPDATE dlt_notification_events SET obsolete=%s,payload=%s,updated_at=clock_timestamp() WHERE id=%s",
                               (e.get("obsolete",False),Jsonb(payload),event_id))
                for ch in set(e.get("attempts",{})) | set(e.get("sent",[])):
                    n=e.get("attempts",{}).get(ch,0); error=e.get("errors",{}).get(ch)
                    status="sent" if ch in e.get("sent",[]) else ("failed" if error else "sending")
                    db.execute("""INSERT INTO dlt_notification_deliveries(event_id,channel,attempts,status,last_error)
                        VALUES (%s,%s,%s,%s,%s) ON CONFLICT(event_id,channel) DO UPDATE SET
                        attempts=GREATEST(dlt_notification_deliveries.attempts,excluded.attempts),
                        status=CASE WHEN dlt_notification_deliveries.status='sent' THEN 'sent' ELSE excluded.status END,
                        last_error=excluded.last_error,version=dlt_notification_deliveries.version+1,
                        last_attempt_at=CASE WHEN excluded.attempts>dlt_notification_deliveries.attempts THEN clock_timestamp() ELSE dlt_notification_deliveries.last_attempt_at END,
                        sent_at=CASE WHEN excluded.status='sent' THEN COALESCE(dlt_notification_deliveries.sent_at,clock_timestamp()) ELSE dlt_notification_deliveries.sent_at END,
                        updated_at=clock_timestamp()""",(event_id,ch,n,status,error))
            return
        values = {"divination_time:"+k:v for k,v in value["issues"].items()} if key=="divination_times" else {key:value}
        for k,v in values.items():
            db.execute("""INSERT INTO dlt_runtime_state(state_key,value) VALUES (%s,%s)
                ON CONFLICT(state_key) DO UPDATE SET value=excluded.value,
                version=dlt_runtime_state.version+1,updated_at=clock_timestamp()""",(k,Jsonb(v)))


def claim_attempt(issue, *, manual_retry, now):
    from .runtime import GenerationBlocked
    from uuid import uuid4
    with connection() as db:
        db.execute("INSERT INTO dlt_ai_attempts(based_on_issue) VALUES (%s) ON CONFLICT DO NOTHING",(issue,))
        row=db.execute("SELECT * FROM dlt_ai_attempts WHERE based_on_issue=%s FOR UPDATE",(issue,)).fetchone()
        if row["attempts"]>=3: raise GenerationBlocked("本期已达三次尝试上限")
        if row["attempts"] and not manual_retry: raise GenerationBlocked("本期已尝试，请在管理页确认重试")
        if row["attempts"] and (not row["last_attempt_at"] or now-row["last_attempt_at"].timestamp()<600):
            raise GenerationBlocked("距上次尝试未满 10 分钟，或旧尝试时间未知，请核对")
        token=uuid4()
        db.execute("""UPDATE dlt_ai_attempts SET attempts=attempts+1,status='running',
            attempt_token=%s,last_attempt_at=%s,version=version+1,updated_at=clock_timestamp()
            WHERE based_on_issue=%s""",(token,datetime.fromtimestamp(now,timezone.utc),issue))
    return token


def finish_attempt(issue, token, status):
    with connection() as db:
        if db.execute("""UPDATE dlt_ai_attempts SET status=%s,version=version+1,updated_at=clock_timestamp()
            WHERE based_on_issue=%s AND attempt_token=%s AND status='running'""",(status,issue,token)).rowcount != 1:
            raise RuntimeError("AI attempt ownership changed")
