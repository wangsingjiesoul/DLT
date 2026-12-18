"""黄金报价、通知和日线采集的命令入口。"""

import argparse
import json
import logging
import os

import psycopg

from server.config import RUNTIME_DIR, env_flag
from server.notifications import PushPlusClient
from .ingestion import GoldHistoryCollector
from .quotes import GoldClient, GoldEndpoint, GoldHourlyRunner, GoldQuotesClient, PublicGoldClient

LOG = logging.getLogger("gold")


def build_gold(*, scheduler_enabled: bool):
    """金价独立配置，微信推送固定走 PushPlus wechat。"""
    try:
        if not env_flag("GOLD_ENABLED", bool(os.getenv("GOLD_API_KEY", "").strip())):
            return None, None
        notify_enabled = env_flag("GOLD_NOTIFY_ENABLED", True)
        source = os.getenv("GOLD_SOURCE", "sina").strip().lower()
        if source not in {"sina", "goldprice"}:
            raise ValueError("GOLD_SOURCE 仅支持 sina 或 goldprice")
        timeout = int(os.getenv("GOLD_TIMEOUT", "15"))
        client = GoldQuotesClient(PublicGoldClient(timeout=timeout),
                                 GoldClient(os.getenv("GOLD_API_KEY", ""), timeout=timeout) if source == "goldprice" else None)
        endpoint = GoldEndpoint(client)
    except ValueError:
        LOG.warning("金价配置无效，请检查 GOLD_* 配置")
        return None, None
    hourly = None
    if scheduler_enabled and notify_enabled:
        token = os.getenv("PUSHPLUS_TOKEN", "").strip()
        if token:
            notifier = PushPlusClient(token, channel="wechat", topic=os.getenv("PUSHPLUS_TOPIC") or None,
                                        recipient=os.getenv("PUSHPLUS_TO") or None)
            try:
                # 通知只取国内金价，独立于网页可选的国际密钥 API。
                hourly = GoldHourlyRunner(client.public_client, notifier, RUNTIME_DIR)
            except (OSError, psycopg.Error) as exc:
                LOG.warning("金价小时任务初始化失败（%s），金价接口继续运行", type(exc).__name__)
        else:
            LOG.warning("金价接口已启用；小时微信推送缺少 PUSHPLUS_TOKEN")
    return endpoint, hourly


def build_gold_history_collector():
    dsn = os.getenv("GOLD_DATABASE_URL", "").strip() or os.getenv("DLT_DATABASE_URL", "").strip()
    if not env_flag("GOLD_HISTORY_ENABLED", bool(dsn)):
        return None
    return GoldHistoryCollector(dsn,
        interval_minutes=int(os.getenv("GOLD_HISTORY_INTERVAL_MINUTES", "60")),
        retry_minutes=int(os.getenv("GOLD_HISTORY_RETRY_MINUTES", "15")))


def command_gold_update(_args: argparse.Namespace) -> int:
    """只采集黄金已收盘日线，不调用 AI、开奖生成或通知。"""
    collector = build_gold_history_collector()
    if collector is None:
        raise ValueError("请配置数据库并启用 GOLD_HISTORY_ENABLED")
    collector.check_schema()
    result = collector.run(force=True)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['status'] == 'success' else 1
