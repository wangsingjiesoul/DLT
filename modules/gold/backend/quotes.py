"""固定品种金价读取与独立的每小时微信推送。"""

from __future__ import annotations

import json
import logging
import re
from server.database import connection
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .calendar import domestic_session_start


GOLD_URL = "https://api.goldprice.dev/v1/spot/XAU-USD-SPOT"
PUBLIC_GOLD_URL = "https://hq.sinajs.cn/list=hf_XAU,gds_AU9999"
BEIJING = timezone(timedelta(hours=8))
LOG = logging.getLogger("modules.gold.backend.quotes")


class GoldError(RuntimeError):
    """只有固定的安全文案可以向 HTTP 调用方公开。"""

    def __init__(self, code="gold_unavailable", message="金价服务暂不可用，请稍后刷新", status=502):
        super().__init__(message)
        self.code, self.status = code, status


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # 不向重定向目标转发 Authorization。
        return None


def utc_now():
    return datetime.now(timezone.utc)


def normalize_quote(value, fetched_at):
    """只保留已校验的公开字段，不透传任意上游数据。"""
    expected = {"symbol": "XAU", "quote_currency": "USD", "unit": "troy_ounce", "contract_type": "spot"}
    try:
        if not isinstance(value, dict) or any(value.get(k) != v for k, v in expected.items()):
            raise ValueError
        raw = value.get("price")
        if not isinstance(raw, str) or not re.fullmatch(r"\d{1,12}(?:\.\d{1,8})?", raw):
            raise ValueError
        price = Decimal(raw)
        if not price.is_finite() or price <= 0:
            raise ValueError
        if type(value.get("is_stale")) is not bool:
            raise ValueError
        stamp = value.get("computed_at")
        if not isinstance(stamp, str) or len(stamp) > 64:
            raise ValueError
        computed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if computed.tzinfo is None or computed > fetched_at + timedelta(minutes=5):
            raise ValueError
        delay = value.get("delayed_minutes")
        if delay is not None and (type(delay) is not int or not 0 <= delay <= 10080):
            raise ValueError
    except (ValueError, TypeError, InvalidOperation, OverflowError):
        raise GoldError("gold_invalid_quote", "金价来源暂未提供有效报价，请稍后刷新") from None
    return {**expected, "instrument": "XAU-USD-SPOT", "provider": "goldprice.dev",
            "price": format(price, "f"), "is_stale": value["is_stale"],
            "computed_at": computed.isoformat(), "fetched_at": fetched_at.isoformat(),
            "delayed_minutes": delay}


def normalize_public_quote(instrument, fields, fetched_at):
    """新浪公开报价：国际伦敦金与上海金 Au99.99，固定字段映射。"""
    try:
        if len(fields) < 14 or not re.fullmatch(r"\d{1,12}(?:\.\d{1,8})?", fields[0]):
            raise ValueError
        price = Decimal(fields[0])
        if not price.is_finite() or price <= 0:
            raise ValueError
        quoted = datetime.strptime(fields[12] + " " + fields[6], "%Y-%m-%d %H:%M:%S").replace(tzinfo=BEIJING)
        if quoted > fetched_at + timedelta(minutes=5):
            raise ValueError
    except (ValueError, TypeError, InvalidOperation, OverflowError):
        raise GoldError("gold_invalid_quote", "公开金价来源暂未提供有效报价") from None
    domestic = instrument == "gds_AU9999"
    age = max(0, int((fetched_at - quoted).total_seconds()))
    return {"instrument": "AU9999-CNY-SPOT" if domestic else "XAU-USD-SPOT",
            "market": "domestic" if domestic else "international", "symbol": "Au99.99" if domestic else "XAU",
            "label": "国内黄金 · Au99.99" if domestic else "国际现货 · 伦敦金",
            "quote_currency": "CNY" if domestic else "USD", "unit": "gram" if domestic else "troy_ounce",
            "contract_type": "spot", "provider": "新浪财经公开行情", "price": format(price, "f"),
            "is_stale": age > 600, "stale_reason": "quote_age" if age > 600 else None,
            "computed_at": quoted.isoformat(), "timestamp_kind": "quote", "fetched_at": fetched_at.isoformat(),
            "quote_age_seconds": age, "delayed_minutes": None}


class PublicGoldClient:
    """读取网页使用的公开报价源，不执行第三方 JavaScript。"""

    def __init__(self, *, timeout=15, opener=None, clock=utc_now):
        if not 1 <= timeout <= 60:
            raise ValueError("GOLD_TIMEOUT 必须为1至60秒")
        self._timeout, self._clock = timeout, clock
        self._open = opener or build_opener(NoRedirect()).open

    def fetch(self):
        req = Request(PUBLIC_GOLD_URL, headers={"Referer": "https://finance.sina.com.cn/",
                                               "User-Agent": "Mozilla/5.0", "Accept": "*/*"})
        try:
            with self._open(req, timeout=self._timeout) as response:
                if response.status != 200 or response.geturl() != PUBLIC_GOLD_URL:
                    raise GoldError()
                body = response.read(65537)
                if len(body) > 65536:
                    raise GoldError()
                # 仅解析固定 ASCII 字段，中文品种名不参与解析或执行。
                source = body.decode("ascii", errors="replace")
        except GoldError:
            raise
        except Exception:
            raise GoldError("gold_public_unavailable", "公开金价来源暂不可用，请稍后刷新") from None
        now = self._clock()
        quotes, errors = [], []
        for instrument in ("hf_XAU", "gds_AU9999"):
            match = re.search(r'var\s+hq_str_' + instrument + r'="([^"\r\n]*)"\s*;', source)
            try:
                if not match:
                    raise GoldError()
                quotes.append(normalize_public_quote(instrument, match[1].split(","), now))
            except GoldError:
                errors.append({"market": "international" if instrument == "hf_XAU" else "domestic",
                               "error": "该市场来源暂未提供有效报价"})
        if not quotes:
            raise GoldError("gold_invalid_quote", "公开金价来源暂未提供有效报价")
        return {"quotes": quotes, "errors": errors, "fetched_at": now.isoformat()}


class GoldQuotesClient:
    """默认两种公开现货；选择 goldprice 时仅国际部分改用密钥 API。"""

    def __init__(self, public_client, api_client=None):
        self.public_client, self.api_client = public_client, api_client

    def fetch(self):
        quotes, errors = [], []
        try:
            public = self.public_client.fetch()
            quotes.extend(q for q in public["quotes"] if not self.api_client or q["market"] == "domestic")
            errors.extend(e for e in public["errors"] if not self.api_client or e["market"] == "domestic")
        except GoldError:
            errors.append({"market": "domestic", "error": "国内公开报价来源暂不可用"})
            if not self.api_client:
                raise
        if self.api_client:
            try:
                quotes.insert(0, {**self.api_client.fetch(), "market": "international", "label": "国际现货 · 伦敦金"})
            except GoldError as exc:
                errors.append({"market": "international", "error": str(exc)})
        if not quotes:
            raise GoldError()
        return {"quotes": quotes, "errors": errors, "fetched_at": utc_now().isoformat()}


class GoldClient:
    def __init__(self, api_key, *, timeout=15, opener=None, clock=utc_now):
        self._api_key = api_key.strip()
        if not self._api_key or any(c.isspace() for c in self._api_key):
            raise ValueError("请配置有效的 GOLD_API_KEY")
        if not 1 <= timeout <= 60:
            raise ValueError("GOLD_TIMEOUT 必须为1至60秒")
        self._timeout = timeout
        self._open = opener or build_opener(NoRedirect()).open
        self._clock = clock

    def fetch(self):
        req = Request(GOLD_URL, headers={"Authorization": "Bearer " + self._api_key,
                                       "Accept": "application/json", "User-Agent": "DLT-gold/1.0"})
        try:
            with self._open(req, timeout=self._timeout) as response:
                if response.geturl() != GOLD_URL or response.status != 200:
                    raise GoldError()
                raw = response.read(65537)
                if len(raw) > 65536:
                    raise GoldError("gold_invalid_quote", "金价来源返回异常，请稍后刷新")
                value = json.loads(raw)
        except HTTPError as exc:
            status = exc.code
            exc.close()
            if status == 429:
                raise GoldError("gold_quota", "金价来源调用额度或频率受限，请稍后刷新", 503) from None
            if status in {401, 403}:
                raise GoldError("gold_auth", "金价来源认证失败，请管理员检查后端配置", 503) from None
            raise GoldError() from None
        except GoldError:
            raise
        except Exception:
            raise GoldError() from None
        return normalize_quote(value, self._clock())


class GoldEndpoint:
    """限制公开接口消耗；每个获准的请求仍然独立读取上游。"""

    def __init__(self, client, *, per_minute=8, monotonic=time.monotonic):
        self.client = client
        self._limit, self._clock = per_minute, monotonic
        self._requests = deque()
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(2)

    def fetch(self):
        with self._lock:
            now = self._clock()
            while self._requests and self._requests[0] <= now - 60:
                self._requests.popleft()
            if len(self._requests) >= self._limit:
                raise GoldError("gold_busy", "金价刷新较频繁，请一分钟后重试", 429)
            self._requests.append(now)
        if not self._slots.acquire(blocking=False):
            raise GoldError("gold_busy", "金价刷新繁忙，请稍后重试", 429)
        try:
            return self.client.fetch()
        finally:
            self._slots.release()


def _format_gold_quote(quote):
    computed = datetime.fromisoformat(quote["computed_at"]).astimezone(BEIJING)
    fetched = datetime.fromisoformat(quote["fetched_at"]).astimezone(BEIJING)
    delay = quote["delayed_minutes"]
    quality = (f"来源延迟 {delay} 分钟" if delay is not None else "来源未承诺固定延迟，以报价时间为准")
    if quote["is_stale"]:
        quality += "；报价较早，可能休市或来源未更新" if quote.get("stale_reason") == "quote_age" else "；来源标记为陈旧报价"
    domestic = quote["quote_currency"] == "CNY"
    unit = "人民币 / 克" if domestic else "美元 / 金衡盎司"
    return [
        "### 国内黄金现货 Au99.99" if domestic else "### 国际黄金现货 XAU/USD", "",
        f"- 金价：**{quote['price']} {unit}**",
        f"- 来源报价时间：{computed:%Y-%m-%d %H:%M:%S}（北京时间）",
        f"- 获取时间：{fetched:%Y-%m-%d %H:%M:%S}（北京时间）",
        f"- 报价状态：{quality}", f"- 来源：{quote['provider']}", "",
    ]


def format_gold_title(value):
    """微信通知列表直接显示本次获取的国内每克报价。"""
    for quote in value.get("quotes", [value]):
        if (quote.get("market") == "domestic"
                and quote.get("quote_currency") == "CNY"
                and quote.get("unit") == "gram"):
            return f"国内金价 {quote['price']} 元/克"
    # 国内来源失败时不能把国际美元报价当作国内金价。
    return "国内金价暂不可用"


def format_gold_message(value):
    quotes = value.get("quotes", [value])
    lines = [f"## {format_gold_title(value)}", ""]
    for quote in quotes:
        lines.extend(_format_gold_quote(quote))
    for error in value.get("errors", []):
        lines.append("- " + error["error"])
    lines.append("现货参考报价，与金店首饰零售价口径不同。")
    return "\n".join(lines)


class GoldHourlyRunner:
    """仅在国内交易时段推送新鲜国内报价；PostgreSQL 原子领取并持久化去重。"""

    def __init__(self, client, notifier, runtime_dir: Path, *, clock=utc_now):
        self.client, self.notifier, self._clock = client, notifier, clock
        runtime_dir.mkdir(parents=True, exist_ok=True)
        self.storage = "postgresql"
        first_due = int(clock().timestamp() // 3600 + 1)
        with self._connect() as db:
            db.execute("INSERT INTO gold_hourly_settings VALUES ('first_due', %s) ON CONFLICT DO NOTHING", (first_due,))

    @contextmanager
    def _connect(self):
        with connection() as db:
            yield db

    def tick(self, now=None):
        now = now or self._clock()
        hour = int(now.timestamp() // 3600)
        with self._connect() as db:
            first_due = db.execute("SELECT value FROM gold_hourly_settings WHERE name='first_due'").fetchone()["value"]
            if hour < first_due:
                return "waiting"
            claimed = db.execute("INSERT INTO gold_hourly_hours VALUES (%s, 'claimed', %s) ON CONFLICT DO NOTHING", (hour, now.isoformat())).rowcount
        if not claimed:
            return "duplicate"
        # 领取提交后才访问外部服务。崩溃/发送超时不重发同一小时，避免重复微信。
        session = domestic_session_start(now)
        status = "skipped_market_closed"
        try:
            if session is not None:
                status = "fetch_failed"
                value = self.client.fetch()
                # 来源可能很慢：临近收盘发起的请求，收盘后也不能再发送。
                checked_at = max(now, self._clock())
                if domestic_session_start(checked_at) != session:
                    status = "skipped_market_closed"
                else:
                    status = "skipped_no_fresh_quote"
                    for quote in value.get("quotes", [value]):
                        if (quote.get("market") != "domestic" or quote.get("quote_currency") != "CNY"
                                or quote.get("unit") != "gram" or quote.get("is_stale") is not False):
                            continue
                        try:
                            stamp = datetime.fromisoformat(quote["computed_at"])
                            if stamp.tzinfo is None or not (session <= stamp <= checked_at):
                                continue
                            if (checked_at - stamp).total_seconds() > 600:
                                continue
                        except (KeyError, TypeError, ValueError):
                            continue
                        quote_at = int(stamp.timestamp())
                        with self._connect() as db:
                            # 发送前原子领取，防止跨整点的两个请求或不确定送达重复通知。
                            fresh = db.execute("INSERT INTO gold_hourly_settings VALUES ('last_quote_at', %s) "
                                               "ON CONFLICT(name) DO UPDATE SET value=excluded.value "
                                               "WHERE gold_hourly_settings.value < excluded.value", (quote_at,)).rowcount
                        if not fresh:
                            status = "skipped_unchanged_quote"
                            break
                        domestic = {"quotes": [quote], "errors": []}
                        status = "send_failed"
                        self.notifier.send_event(format_gold_title(domestic), format_gold_message(domestic))
                        status = "sent"
                        break
        except Exception as exc:
            LOG.warning("金价小时任务未完成（%s），下个整点继续", type(exc).__name__)
        with self._connect() as db:
            db.execute("UPDATE gold_hourly_hours SET status=%s, updated_at=%s WHERE hour=%s", (status, self._clock().isoformat(), hour))
        return status


def start_gold_scheduler(runner):
    def loop():
        while True:
            try:
                runner.tick()
            except Exception as exc:
                LOG.warning("金价调度器暂不可用（%s）", type(exc).__name__)
            time.sleep(10)
    thread = threading.Thread(target=loop, name="gold-hourly", daemon=True)
    thread.start()
    return thread
