"""SGE Au99.99 closed daily bars: bounded fetch, PostgreSQL lease and atomic import."""
from __future__ import annotations

import json
import logging
import re
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.request import Request, urlopen
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .gold_history import INSTRUMENT

SOURCE_URL = "https://www.sge.com.cn/graph/Dailyhq"
JOB = "sge-au9999-daily"
SHANGHAI = timezone(timedelta(hours=8))
LOG = logging.getLogger(__name__)
MAX_BYTES = 2_000_000


class GoldSourceError(ValueError):
    pass


@dataclass(frozen=True)
class Bar:
    trade_date: date
    open: Decimal
    close: Decimal
    low: Decimal
    high: Decimal


def parse_daily(payload: bytes, now: datetime):
    if now.tzinfo is None:
        raise ValueError("An aware collection time is required")
    try:
        document = json.loads(payload, parse_float=Decimal, parse_int=Decimal)
    except (ValueError, UnicodeError):
        raise GoldSourceError("invalid_source_json") from None
    rows = document.get("time") if isinstance(document, dict) else None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10000:
        raise GoldSourceError("invalid_source_shape")
    local = now.astimezone(SHANGHAI)
    cutoff = local.date() if (local.hour, local.minute) >= (16, 30) else local.date()-timedelta(days=1)
    bars, rejected, deferred = {}, 0, 0
    for row in rows:
        try:
            if not isinstance(row, list) or len(row) != 5 or not isinstance(row[0], str):
                raise ValueError
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row[0]):
                raise ValueError
            day = date.fromisoformat(row[0])
            if day > local.date():
                raise ValueError
            if day > cutoff:
                deferred += 1
                continue
            values = []
            for v in row[1:]:
                if isinstance(v, bool) or v is None:
                    raise ValueError
                number = Decimal(str(v))
                if not number.is_finite() or number <= 0 or number >= Decimal("1e12") or number != number.quantize(Decimal("0.000001")):
                    raise ValueError
                values.append(number)
            bar = Bar(day, *values)  # Source order: date, open, close, low, high.
            if not bar.low <= min(bar.open, bar.close) <= max(bar.open, bar.close) <= bar.high:
                raise ValueError
        except (ValueError, InvalidOperation, TypeError):
            rejected += 1
            continue
        if day in bars and bars[day] != bar:
            raise GoldSourceError("conflicting_source_dates")
        bars[day] = bar
    if not bars:
        raise GoldSourceError("no_valid_closed_bars")
    return sorted(bars.values(), key=lambda b: b.trade_date), rejected, deferred


class GoldHistoryCollector:
    def __init__(self, dsn: str, *, schema="public", opener=urlopen,
                 clock=lambda: datetime.now(timezone.utc), interval_minutes=60, retry_minutes=15):
        if not dsn.strip() or not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema):
            raise ValueError("Gold history database configuration invalid")
        if not 5 <= interval_minutes <= 1440 or not 1 <= retry_minutes <= 1440:
            raise ValueError("Gold history collection interval invalid")
        self.dsn, self.schema, self.opener, self.clock = dsn, schema, opener, clock
        self.interval = timedelta(minutes=interval_minutes)
        self.retry = timedelta(minutes=retry_minutes)
        self.stop_event = threading.Event()
        self.last_result = None

    @contextmanager
    def connect(self):
        with psycopg.connect(self.dsn, connect_timeout=5, row_factory=dict_row,
                             options="-c statement_timeout=10000 -c lock_timeout=3000") as db:
            db.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(self.schema)))
            yield db

    def check_schema(self):
        with self.connect() as db:
            db.execute("SELECT trade_date FROM gold_daily_prices LIMIT 0")
            row = db.execute("""SELECT status,added,revised,rejected,deferred,latest_trade_date,
                last_success_at,last_error FROM gold_history_ingestion_state WHERE job_name=%s""",(JOB,)).fetchone()
        if row:
            self.last_result = {k:v.isoformat() if isinstance(v,(date,datetime)) else v
                for k,v in row.items()}

    def fetch(self):
        request = Request(SOURCE_URL, data=b"instid=Au99.99", headers={
            "User-Agent": "Mozilla/5.0 (DLT Gold Daily Collector)",
            "Referer": "https://www.sge.com.cn/sjzx/mrhqsj",
            "Content-Type": "application/x-www-form-urlencoded"})
        with self.opener(request, timeout=25) as response:
            payload = response.read(MAX_BYTES+1)
        if len(payload) > MAX_BYTES:
            raise GoldSourceError("source_response_too_large")
        return payload

    def claim(self, now, *, force=False):
        token = uuid4()
        with self.connect() as db:
            db.execute("INSERT INTO gold_history_ingestion_state(job_name) VALUES (%s) ON CONFLICT DO NOTHING", (JOB,))
            row = db.execute("""UPDATE gold_history_ingestion_state SET lease_token=%s,
                lease_until=%s,status='running',last_attempt_at=%s,updated_at=clock_timestamp()
                WHERE job_name=%s AND (lease_token IS NULL OR lease_until<=%s)
                AND (%s OR next_run_at<=%s) RETURNING job_name""",
                (token, now+timedelta(minutes=5), now, JOB, now, force, now)).fetchone()
        return token if row else None

    def store(self, token, bars, fetched_at, rejected, deferred):
        now = self.clock()
        with self.connect() as db:
            owner = db.execute("""SELECT job_name FROM gold_history_ingestion_state
                WHERE job_name=%s AND lease_token=%s AND lease_until>%s FOR UPDATE""", (JOB,token,now)).fetchone()
            if not owner:
                return {"status":"lease_lost"}
            db.execute("""CREATE TEMP TABLE gold_bars_stage (
                trade_date date PRIMARY KEY,open_price numeric,close_price numeric,low_price numeric,high_price numeric,
                raw_payload jsonb) ON COMMIT DROP""")
            with db.cursor() as cur:
                cur.executemany("INSERT INTO gold_bars_stage VALUES (%s,%s,%s,%s,%s,%s)",
                    [(b.trade_date,b.open,b.close,b.low,b.high,Jsonb([b.trade_date.isoformat(),str(b.open),str(b.close),str(b.low),str(b.high)])) for b in bars])
            added = db.execute("""INSERT INTO gold_daily_prices(instrument,trade_date,open_price,close_price,
                low_price,high_price,source,source_url,raw_payload,fetched_at)
                SELECT %s,trade_date,open_price,close_price,low_price,high_price,'sge',%s,
                    jsonb_build_object('ohlc',raw_payload),%s FROM gold_bars_stage
                ON CONFLICT(instrument,trade_date) DO NOTHING""",(INSTRUMENT,SOURCE_URL,fetched_at)).rowcount
            revised = db.execute("""UPDATE gold_daily_prices p SET open_price=b.open_price,
                close_price=b.close_price,low_price=b.low_price,high_price=b.high_price,
                source='sge',source_url=%s,raw_payload=COALESCE(p.raw_payload,'{}'::jsonb)||jsonb_build_object('ohlc',b.raw_payload),fetched_at=%s
                FROM gold_bars_stage b WHERE p.instrument=%s AND p.trade_date=b.trade_date AND p.fetched_at<=%s
                AND (p.open_price,p.close_price,p.low_price,p.high_price) IS DISTINCT FROM
                    (b.open_price,b.close_price,b.low_price,b.high_price)""",(SOURCE_URL,fetched_at,INSTRUMENT,fetched_at)).rowcount
            latest = db.execute("SELECT max(trade_date) AS day FROM gold_daily_prices WHERE instrument=%s",(INSTRUMENT,)).fetchone()['day']
            db.execute("""UPDATE gold_history_ingestion_state SET status='success',lease_token=NULL,
                lease_until=NULL,next_run_at=%s,last_success_at=%s,latest_trade_date=%s,
                added=%s,revised=%s,rejected=%s,deferred=%s,last_error=NULL,updated_at=clock_timestamp() WHERE job_name=%s""",
                (now+self.interval,now,latest,added,revised,rejected,deferred,JOB))
        return {"status":"success","added":added,"revised":revised,"rejected":rejected,
                "deferred":deferred,"latest_trade_date":latest.isoformat() if latest else None}

    def run(self, *, force=False):
        token = self.claim(self.clock(), force=force)
        if token is None:
            return {"status":"not_due_or_busy"}
        try:
            payload = self.fetch()
            fetched_at = self.clock()
            bars, rejected, deferred = parse_daily(payload, fetched_at)
            result = self.store(token,bars,fetched_at,rejected,deferred)
        except Exception as exc:
            # Only record the exception type; upstream content and database credentials stay private.
            now = self.clock()
            with self.connect() as db:
                db.execute("""UPDATE gold_history_ingestion_state SET status='failed',lease_token=NULL,
                    lease_until=NULL,next_run_at=%s,last_error=%s,updated_at=clock_timestamp()
                    WHERE job_name=%s AND lease_token=%s""",(now+self.retry,type(exc).__name__,JOB,token))
            result = {"status":"failed","error":type(exc).__name__}
        self.last_result = result
        return result

    def start(self):
        self.check_schema()
        def loop():
            while not self.stop_event.is_set():
                try:
                    result = self.run()
                    if result['status'] != 'not_due_or_busy':
                        LOG.info("Gold daily collection: %s", json.dumps(result))
                except Exception as exc:
                    LOG.warning("Gold daily collection unavailable (%s)",type(exc).__name__)
                self.stop_event.wait(30)
        thread = threading.Thread(target=loop,name="gold-daily-history",daemon=True)
        thread.start()
        return thread
