"""上金所 Au99.99 日线只读查询，与即时报价和采集任务相互独立。"""

from __future__ import annotations

import math
import re
import threading
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from urllib.parse import parse_qs


INSTRUMENT = "AU9999-CNY-SPOT"
MAX_SERIES_POINTS = 10000


class GoldHistoryError(Exception):
    def __init__(self, code="gold_history_unavailable", message="历史金价暂不可用，请稍后重试", status=503):
        super().__init__(message)
        self.code, self.status = code, status


@dataclass(frozen=True)
class HistoryQuery:
    start_date: date | None = None
    end_date: date | None = None
    page: int = 1
    page_size: int = 20
    order: str = "desc"

    @classmethod
    def parse(cls, query: str, *, series=False):
        # 拒绝重复参数，避免代理和应用对同一 URL 的解释不一致。
        values = parse_qs(query, keep_blank_values=True, max_num_fields=10)
        allowed = {"start_date", "end_date"} if series else {"start_date", "end_date", "page", "page_size", "order"}
        if set(values) - allowed or any(len(v) != 1 for v in values.values()):
            raise ValueError("查询参数不支持或重复")

        def calendar_day(name):
            text = values.get(name, [""])[0]
            if not text:
                return None
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
                raise ValueError("日期格式必须为 YYYY-MM-DD")
            try:
                return date.fromisoformat(text)
            except ValueError:
                raise ValueError("日期无效") from None

        def integer(name, default, maximum):
            text = values.get(name, [str(default)])[0]
            if not re.fullmatch(r"[0-9]{1,7}", text) or not 1 <= int(text) <= maximum:
                raise ValueError(f"{name} 必须为 1 至 {maximum} 的整数")
            return int(text)

        start, end = calendar_day("start_date"), calendar_day("end_date")
        if start and end and start > end:
            raise ValueError("开始日期不能晚于结束日期")
        order = values.get("order", ["desc"])[0]
        if order not in {"asc", "desc"}:
            raise ValueError("order 仅支持 asc 或 desc")
        return cls(start, end, integer("page", 1, 1000000), integer("page_size", 20, 100), order)

    def filters(self):
        return {"start_date": self.start_date.isoformat() if self.start_date else None,
                "end_date": self.end_date.isoformat() if self.end_date else None}


def _serialize(row):
    # Decimal 保持为字符串，避免把数据库六位精度经浮点再序列化；NULL 原样保留。
    return {key: format(value, "f") if isinstance(value, Decimal) else
            value.isoformat() if isinstance(value, (date, datetime)) else value
            for key, value in row.items()}


class GoldHistoryStore:
    def __init__(self, dsn: str):
        if not dsn.strip():
            raise ValueError("GOLD_DATABASE_URL 不能为空")
        self._dsn = dsn
        self._slots = threading.BoundedSemaphore(4)

    def fetch(self, query: HistoryQuery, *, series=False):
        if not self._slots.acquire(blocking=False):
            raise GoldHistoryError("gold_history_busy", "历史查询繁忙，请稍后重试", 429)
        try:
            # 延迟导入使未配置历史数据库的旧部署仍能启动，缺失依赖时仅历史查询失败。
            import psycopg
            from psycopg.rows import dict_row

            where, params = ["instrument = %s"], [INSTRUMENT]
            if query.start_date:
                where.append("trade_date >= %s")
                params.append(query.start_date)
            if query.end_date:
                where.append("trade_date <= %s")
                params.append(query.end_date)
            condition = " AND ".join(where)
            # 连接和事务均受限；单个公众请求不能长期占用数据库连接。
            with psycopg.connect(self._dsn, connect_timeout=5, row_factory=dict_row,
                                 options="-c statement_timeout=5000 -c default_transaction_read_only=on") as conn:
                with conn.cursor() as cur:
                    # count 和当前页使用同一快照，避免同时补数导致分页统计相互矛盾。
                    cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    if series:
                        cur.execute(f"SELECT trade_date, open_price, close_price, high_price, low_price FROM public.gold_daily_prices WHERE {condition} ORDER BY trade_date ASC LIMIT %s", [*params, MAX_SERIES_POINTS + 1])
                        items = cur.fetchall()
                        if len(items) > MAX_SERIES_POINTS:
                            raise GoldHistoryError("gold_history_range_too_large", "历史图表最多显示 10000 个交易日，请缩小日期范围", 400)
                        return {"instrument": INSTRUMENT, "unit": "CNY/gram", "filters": query.filters(),
                                "items": [_serialize(row) for row in items], "total": len(items)}
                    cur.execute(f"SELECT count(*) AS total FROM public.gold_daily_prices WHERE {condition}", params)
                    total = cur.fetchone()["total"]
                    # 唯一动态 SQL 标识来自固定白名单，不接受用户提供的 SQL 片段。
                    direction = "ASC" if query.order == "asc" else "DESC"
                    cur.execute(f"""SELECT instrument, trade_date, open_price, high_price, low_price,
                        close_price, volume_kg, turnover_cny, source, source_url, fetched_at, updated_at
                        FROM public.gold_daily_prices WHERE {condition}
                        ORDER BY trade_date {direction} LIMIT %s OFFSET %s""",
                                [*params, query.page_size, (query.page - 1) * query.page_size])
                    return {"instrument": INSTRUMENT, "unit": "CNY/gram", "filters": query.filters(),
                            "items": [_serialize(row) for row in cur.fetchall()], "page": query.page,
                            "page_size": query.page_size, "order": query.order, "total": total,
                            "total_pages": max(1, math.ceil(total / query.page_size))}
        except GoldHistoryError:
            raise
        except Exception:
            # 连接失败、权限错误与缺表不反射主机、用户名、密码或数据库异常文本。
            raise GoldHistoryError() from None
        finally:
            self._slots.release()
