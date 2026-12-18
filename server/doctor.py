"""站点部署体检。"""

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfoNotFoundError

import psycopg

from modules.dlt.backend.cli import DATA_PATH, build_ai_selector, build_notifiers, prediction_policy
from modules.dlt.backend.data import load_draws
from modules.dlt.backend.notifier import PushPlusNotifier, QmsgNotifier
from modules.dlt.backend.scheduler import load_timezone, retry_minutes, schedule_config
from modules.gold.backend.cli import build_gold_history_collector
from modules.gold.backend.quotes import GoldClient, PublicGoldClient
from .config import RUNTIME_DIR, env_flag, log_level, parse_port


def _safe_notifier_id(notifier: QmsgNotifier | PushPlusNotifier) -> str:
    """返回不包含群号、接收人和凭证的通知渠道名称。"""
    if isinstance(notifier, QmsgNotifier):
        return "qmsg:group" if notifier.group else "qmsg:direct"
    return f"pushplus:{notifier.channel}"


def build_doctor_report(
    *,
    data_path: Path = DATA_PATH,
    runtime_dir: Path = RUNTIME_DIR,
) -> dict[str, Any]:
    """执行不联网、不发消息的部署体检，并返回不含凭证的结构化结果。"""
    report: dict[str, Any] = {}
    core_ok = True

    try:
        policy = prediction_policy()
        report["prediction"] = {"policy": policy, "ai_required_for_prediction": policy == "ai_seeded"}
    except ValueError:
        policy = "invalid"
        core_ok = False
        report["prediction"] = {"policy": None, "error": "正式选号策略无效"}

    try:
        report["web"] = {"valid": True, "port": parse_port(os.getenv("DLT_PORT", "8000")), "log_level": log_level()}
    except ValueError as exc:
        core_ok = False
        report["web"] = {"valid": False, "error": str(exc)}

    try:
        draws = load_draws(data_path)
        report["data"] = {
            "ok": True,
            "draw_count": len(draws),
            "latest_issue": draws[0]["issue"],
            "latest_date": draws[0]["date"],
        }
    except (ValueError, OSError, RuntimeError, psycopg.Error):
        core_ok = False
        report["data"] = {"ok": False, "error": "历史数据读取或校验失败"}

    try:
        runtime_dir.mkdir(parents=True, exist_ok=True)
        # 临时文件在关闭后自动删除，用于验证 Docker 命名卷或本地目录确实可写。
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=runtime_dir, prefix=".doctor.") as handle:
            handle.write("ok")
            handle.flush()
        report["runtime"] = {"writable": True}
    except OSError:
        core_ok = False
        report["runtime"] = {"writable": False, "error": "运行目录不可写"}

    ai_config_valid = True
    try:
        selector, ai_required = build_ai_selector()
        report["ai"] = {
            "configured": selector is not None,
            "required": ai_required or policy == "ai_seeded",
            "model": selector.model if selector is not None else None,
        }
    except (ValueError, OSError):
        ai_config_valid = False
        if policy == "ai_seeded":
            core_ok = False
        report["ai"] = {"configured": False, "required": False, "model": None, "error": "AI 配置无效"}

    notifier_config_valid = True
    try:
        notifiers = build_notifiers(required=False)
        report["notifications"] = {
            "configured": bool(notifiers),
            "channels": [_safe_notifier_id(notifier) for notifier in notifiers],
        }
    except (ValueError, OSError):
        notifier_config_valid = False
        core_ok = False
        report["notifications"] = {"configured": False, "channels": [], "error": "通知配置无效"}

    try:
        hour, minute, weekdays = schedule_config()
        timezone_name = os.getenv("DLT_TIMEZONE", "Asia/Shanghai")
        _timezone, timezone_source = load_timezone(timezone_name)
        interval = retry_minutes()
        report["schedule"] = {
            "valid": True,
            "timezone": timezone_name,
            "timezone_source": timezone_source,
            "time": f"{hour:02d}:{minute:02d}",
            "weekdays": sorted(weekdays),
            "retry_minutes": interval,
        }
    except (ValueError, OSError, ZoneInfoNotFoundError):
        core_ok = False
        report["schedule"] = {"valid": False, "error": "定时或时区配置无效"}

    ai = report["ai"]
    try:
        gold_enabled = env_flag("GOLD_ENABLED", bool(os.getenv("GOLD_API_KEY", "").strip()))
        gold_notify = gold_enabled and env_flag("GOLD_NOTIFY_ENABLED", True)
        gold_source = os.getenv("GOLD_SOURCE", "sina").strip().lower()
        if gold_enabled:
            if gold_source not in {"sina", "goldprice"}:
                raise ValueError
            timeout = int(os.getenv("GOLD_TIMEOUT", "15"))
            PublicGoldClient(timeout=timeout)
            if gold_source == "goldprice":
                GoldClient(os.getenv("GOLD_API_KEY", ""), timeout=timeout)
        gold_valid = not gold_notify or bool(os.getenv("PUSHPLUS_TOKEN", "").strip())
        report["gold"] = {"enabled": gold_enabled, "valid": gold_valid,
                          "source": gold_source, "markets": ["international", "domestic"],
                          "hourly_wechat": gold_notify, "timezone": "Asia/Shanghai",
                          "schedule": "每小时整点，首次启动后下一整点开始"}
        if not gold_valid:
            report["gold"]["error"] = "小时微信推送需要 PUSHPLUS_TOKEN"
    except ValueError:
        gold_valid = False
        report["gold"] = {"valid": False, "error": "金价配置无效，请检查 GOLD_* 配置"}
    # doctor 不连接数据库，只报告是否配置及驱动可用性，绝不输出连接 URL。
    import importlib.util
    history_enabled = bool((os.getenv("GOLD_DATABASE_URL", "").strip() or os.getenv("DLT_DATABASE_URL", "").strip()))
    history_valid = not history_enabled or importlib.util.find_spec("psycopg") is not None
    report["gold_history"] = {"enabled": history_enabled, "valid": history_valid,
                              "connection_checked": False}
    try:
        collector = build_gold_history_collector()
        report["gold_history"].update(auto_update=collector is not None,
            interval_minutes=int(collector.interval.total_seconds()/60) if collector else None,
            retry_minutes=int(collector.retry.total_seconds()/60) if collector else None)
    except ValueError:
        history_valid = False
        report["gold_history"].update(valid=False,error="黄金历史采集配置无效")
    if not history_valid:
        report["gold_history"]["error"] = "历史金价缺少 psycopg，请安装 requirements.txt 或重建镜像"
    notifications = report["notifications"]
    schedule = report["schedule"]
    deployment_ready = bool(
        core_ok
        and ai_config_valid and ai.get("configured") and ai.get("required")
        and notifier_config_valid
        and notifications.get("configured")
        and schedule.get("valid")
        and gold_valid
        and history_valid
    )
    report["ok"] = core_ok
    report["deployment_ready"] = deployment_ready
    report["notice"] = "本检查读取 PostgreSQL，不访问开奖源或 AI，不会发送通知。"

    return report


def command_doctor(args: argparse.Namespace) -> int:
    """CLI：在不联网、不发消息的前提下检查部署所需配置。"""
    report = build_doctor_report()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.deployment:
        return 0 if report["deployment_ready"] else 1
    return 0 if report["ok"] else 1
