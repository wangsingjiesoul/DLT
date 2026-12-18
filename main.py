"""大乐透推荐服务命令行入口。"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import uuid
import tempfile
import threading
import psycopg
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from time import sleep
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dlt.ai import AIConfigError, AISelectionError, OpenAICompatibleSelector
from dlt.automation import AutomationRunner
from dlt.data import load_draws, write_json_atomic
from dlt.notifier import (
    NotificationConfigError,
    PushPlusNotifier,
    QmsgNotifier,
    format_prediction_markdown,
    format_prediction_text,
)
from dlt.predictor import generate_prediction, prediction_profile
from dlt.updater import update_data
from dlt.web import serve
from dlt.admin import AdminController, admin_token
from dlt.runtime import PredictionStore, cached_prediction, operation_lock
from dlt.journal import PredictionJournal
from dlt.divination_time import record_divination_time, resolve_divination_time
from dlt.gold import GoldClient, GoldEndpoint, GoldHourlyRunner, GoldQuotesClient, PublicGoldClient, start_gold_scheduler
from dlt.gold_history import GoldHistoryStore
from dlt.gold_ingestion import GoldHistoryCollector


ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "postgresql"  # compatibility argument, never read as a file
RUNTIME_DIR = ROOT / "runtime"
WEB_ROOT = ROOT / "web"
LOG = logging.getLogger("dlt")

# 这个类型别名表示“输入开奖列表，输出预测字典”的函数，便于初学者理解依赖注入。
PredictFunction = Callable[[list[dict[str, Any]]], dict[str, Any]]


def load_env_file(path: Path = ROOT / ".env") -> None:
    """读取简单 KEY=VALUE 配置；已有系统环境变量优先。"""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key.replace("_", "").isalnum():
            os.environ.setdefault(key, value)


def _env_flag(name: str, default: bool = False) -> bool:
    """把环境变量中的 true/false 文本转换成 Python 布尔值。"""
    raw_value = os.getenv(name)
    if raw_value is None or not raw_value.strip():
        return default
    value = raw_value.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise AIConfigError(f"{name} 必须填写 true 或 false")


def build_ai_selector() -> tuple[OpenAICompatibleSelector | None, bool]:
    """从环境变量构造 AI 客户端；密钥只在内存中使用。"""
    enabled = _env_flag("AI_ENABLED")
    required = _env_flag("AI_REQUIRED")
    if required and not enabled:
        raise AIConfigError("AI_REQUIRED=true 时必须同时设置 AI_ENABLED=true")
    if not enabled:
        return None, False
    try:
        timeout = int(os.getenv("AI_TIMEOUT", "30"))
    except ValueError as exc:
        raise AIConfigError("AI_TIMEOUT 必须是整数秒") from exc
    selector = OpenAICompatibleSelector(
        base_url=os.getenv("AI_BASE_URL", "https://api.openai.com/v1"),
        api_key=os.getenv("AI_API_KEY", ""),
        model=os.getenv("AI_MODEL", ""),
        timeout=timeout,
    )
    return selector, required


def prediction_policy() -> str:
    """读取正式选号策略；默认由AI十组先验驱动系统生成。"""
    policy = os.getenv("PREDICTION_POLICY", "ai_seeded").strip().lower()
    if policy != "ai_seeded":
        raise AIConfigError("旧策略已停用，PREDICTION_POLICY 请使用 ai_seeded")
    return policy


def build_predict_function() -> tuple[PredictFunction, str]:
    selector, _required = build_ai_selector()
    if selector is None:
        raise AIConfigError("ai_seeded 需要 AI_ENABLED=true 及有效的模型配置")
    def predict(draws):
        return generate_prediction(draws, ai_selector=selector, ai_required=True, model_policy="ai_seeded")
    return predict, prediction_profile(selector, True, model_policy="ai_seeded")


def notification_provider() -> str:
    """确定使用哪个通知服务，并兼容旧版“根据已配置密钥自动判断”。"""
    provider = os.getenv("NOTIFY_PROVIDER", "").strip().lower()
    if not provider:
        if os.getenv("QMSG_KEY", "").strip():
            provider = "qmsg"
        elif os.getenv("PUSHPLUS_TOKEN", "").strip():
            provider = "pushplus"
        else:
            provider = "qmsg"
    if provider not in {"qmsg", "pushplus"}:
        raise NotificationConfigError("NOTIFY_PROVIDER 仅支持 qmsg 或 pushplus")
    return provider


def build_notifiers(required: bool = False) -> list[QmsgNotifier | PushPlusNotifier]:
    """根据环境变量构造一个或多个通知器。"""
    provider = notification_provider()

    if provider == "qmsg":
        key = os.getenv("QMSG_KEY", "").strip()
        if not key:
            if required:
                raise NotificationConfigError("请先配置 QMSG_KEY")
            return []
        return [QmsgNotifier(key, group=os.getenv("QMSG_GROUP") or None)]

    if provider == "pushplus":
        token = os.getenv("PUSHPLUS_TOKEN", "").strip()
        if not token:
            if required:
                raise NotificationConfigError("请先配置 PUSHPLUS_TOKEN")
            return []
        raw_channels = os.getenv("PUSHPLUS_CHANNELS", "").strip()
        channels = [value.strip().lower() for value in raw_channels.split(",") if value.strip()]
        if not channels:
            channels = [os.getenv("PUSHPLUS_CHANNEL", "wechat").strip().lower()]
        channels = list(dict.fromkeys(channels))
        return [
            PushPlusNotifier(
                token,
                channel=channel,
                topic=os.getenv("PUSHPLUS_TOPIC") or None,
                recipient=os.getenv("PUSHPLUS_TO") or None,
                option=(os.getenv("PUSHPLUS_OPTION") or None) if channel == "qq" else None,
            )
            for channel in channels
        ]

    raise AssertionError("unreachable")


def build_runner(*, notifier_required: bool = False, predict_func: PredictFunction | None = None) -> AutomationRunner:
    """组装自动化流程；Web、手动执行和定时任务都复用它。"""
    if predict_func is None:
        predict_func, _profile = build_predict_function()
    else:
        selector, required = build_ai_selector()
        _profile = prediction_profile(selector, required)
    return AutomationRunner(
        data_path=DATA_PATH,
        runtime_dir=RUNTIME_DIR,
        notifiers=build_notifiers(required=notifier_required),
        predict_func=predict_func,
        profile=_profile,
    )


def build_gold(*, scheduler_enabled: bool):
    """金价独立配置，微信推送固定走 PushPlus wechat。"""
    try:
        if not _env_flag("GOLD_ENABLED", bool(os.getenv("GOLD_API_KEY", "").strip())):
            return None, None
        notify_enabled = _env_flag("GOLD_NOTIFY_ENABLED", True)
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
            notifier = PushPlusNotifier(token, channel="wechat", topic=os.getenv("PUSHPLUS_TOPIC") or None,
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
    if not _env_flag("GOLD_HISTORY_ENABLED", bool(dsn)):
        return None
    return GoldHistoryCollector(dsn,
        interval_minutes=int(os.getenv("GOLD_HISTORY_INTERVAL_MINUTES", "60")),
        retry_minutes=int(os.getenv("GOLD_HISTORY_RETRY_MINUTES", "15")))


def _schedule_config() -> tuple[int, int, set[int]]:
    """解析每天执行时刻和开奖星期，发现错误时尽早停止启动。"""
    raw_time = os.getenv("DLT_SCHEDULE_TIME", "22:35")
    try:
        hour_text, minute_text = raw_time.split(":", 1)
        hour, minute = int(hour_text), int(minute_text)
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError
        weekdays = {int(value.strip()) for value in os.getenv("DLT_SCHEDULE_WEEKDAYS", "0,2,5").split(",")}
        if not weekdays or not weekdays <= set(range(7)):
            raise ValueError
    except ValueError as exc:
        raise ValueError("定时配置无效：DLT_SCHEDULE_TIME 应为 HH:MM，星期应为 0-6") from exc
    return hour, minute, weekdays


def _retry_minutes() -> int:
    """读取开奖未更新时的重试间隔，并拒绝非整数配置。"""
    try:
        return max(1, int(os.getenv("DLT_SCHEDULE_RETRY_MINUTES", "10")))
    except ValueError as exc:
        raise ValueError("DLT_SCHEDULE_RETRY_MINUTES 必须是整数分钟") from exc


def _load_timezone(name: str) -> tuple[tzinfo, str]:
    """读取 IANA 时区；Windows 缺少时区库时为北京时间提供安全后备。

    Linux/Docker 会优先使用完整的 ``Asia/Shanghai`` 规则。部分 Windows
    Python 没有自带 IANA 数据，但中国大陆自 1991 年后一直使用 UTC+8，
    因此本项目面向当前开奖调度时可安全退回固定 UTC+8。
    """
    try:
        return ZoneInfo(name), "iana"
    except ZoneInfoNotFoundError as exc:
        if name == "Asia/Shanghai":
            return timezone(timedelta(hours=8), name), "fixed-utc+8-fallback"
        raise ValueError(f"找不到时区：{name}") from exc


def _port(value: str | int) -> int:
    """CLI 与离线体检共用端口校验，延迟到所选命令解析时执行。"""
    try:
        port = int(value)
    except (ValueError, TypeError) as exc:
        raise ValueError("DLT_PORT 必须是 1 到 65535 的整数") from exc
    if not 1 <= port <= 65535:
        raise ValueError("DLT_PORT 必须是 1 到 65535 的整数")
    return port


def _log_level() -> str:
    value = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    if value not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ValueError("LOG_LEVEL 必须是 DEBUG/INFO/WARNING/ERROR/CRITICAL")
    return value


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
        report["web"] = {"valid": True, "port": _port(os.getenv("DLT_PORT", "8000")), "log_level": _log_level()}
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
        hour, minute, weekdays = _schedule_config()
        timezone_name = os.getenv("DLT_TIMEZONE", "Asia/Shanghai")
        _timezone, timezone_source = _load_timezone(timezone_name)
        retry_minutes = _retry_minutes()
        report["schedule"] = {
            "valid": True,
            "timezone": timezone_name,
            "timezone_source": timezone_source,
            "time": f"{hour:02d}:{minute:02d}",
            "weekdays": sorted(weekdays),
            "retry_minutes": retry_minutes,
        }
    except (ValueError, OSError, ZoneInfoNotFoundError):
        core_ok = False
        report["schedule"] = {"valid": False, "error": "定时或时区配置无效"}

    ai = report["ai"]
    try:
        gold_enabled = _env_flag("GOLD_ENABLED", bool(os.getenv("GOLD_API_KEY", "").strip()))
        gold_notify = gold_enabled and _env_flag("GOLD_NOTIFY_ENABLED", True)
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


def start_scheduler(runner: AutomationRunner) -> threading.Thread:
    """在后台线程中按北京时间触发更新；数据未发布时按间隔重试。"""
    hour, minute, weekdays = _schedule_config()
    timezone_name = os.getenv("DLT_TIMEZONE", "Asia/Shanghai")
    schedule_timezone, _timezone_source = _load_timezone(timezone_name)
    retry_minutes = _retry_minutes()

    def loop() -> None:
        # 这些变量只存在内存中；真正的通知去重状态由 AutomationRunner 落盘。
        last_success_date = None
        last_attempt_at = None
        LOG.info(
            "自动任务已启用：星期 %s %02d:%02d %s，未更新时每 %s 分钟重试",
            sorted(weekdays), hour, minute, timezone_name, retry_minutes,
        )
        while True:
            now = datetime.now(schedule_timezone)
            after_start = (now.hour, now.minute) >= (hour, minute)
            retry_due = last_attempt_at is None or (now - last_attempt_at).total_seconds() >= retry_minutes * 60
            due = now.weekday() in weekdays and after_start and retry_due
            if due:
                last_attempt_at = now
                try:
                    if last_success_date == now.date():
                        runner.retry_notifications()
                        sleep(20)
                        continue
                    result = runner.run(update=True, notify=True, expected_latest_date=now.date().isoformat())
                    if result["fresh"] and result.get("prediction") is not None:
                        last_success_date = now.date()
                        LOG.info(
                            "自动周期完成：目标期号=%s，AI=%s，已通知=%s",
                            result["prediction"]["target_issue"],
                            result["prediction"].get("ai", {}).get("status", "unknown"),
                            result["notified"],
                        )
                    else:
                        LOG.warning("开奖源尚未更新到 %s，将稍后重试", now.date().isoformat())
                except Exception as exc:
                    LOG.warning("自动周期暂停（%s）；后续检查受持久化调用次数限制", type(exc).__name__)
            sleep(20)

    thread = threading.Thread(target=loop, name="dlt-scheduler", daemon=True)
    thread.start()
    return thread


def command_update(_args: argparse.Namespace) -> int:
    """CLI：只更新历史开奖文件。"""
    with operation_lock(RUNTIME_DIR):
        result = update_data(DATA_PATH)
        if ((result.get("added") or result.get("updated"))
                and isinstance(result.get("latest_issue"), str)):
            record_divination_time(RUNTIME_DIR, result["latest_issue"], source="remote-cli")
        result["journal"] = PredictionJournal(RUNTIME_DIR).reconcile(load_draws(DATA_PATH))
    print(json.dumps({key: value for key, value in result.items() if key != "draws"}, ensure_ascii=False, indent=2))
    return 0


def command_predict(_args: argparse.Namespace) -> int:
    """CLI：生成当前配置对应的预测并保存。"""
    predict_func, profile = build_predict_function()
    with operation_lock(RUNTIME_DIR):
        prediction = PredictionStore(RUNTIME_DIR, predict_func, profile).generate(load_draws(DATA_PATH), locked=True)
    print(json.dumps(prediction, ensure_ascii=False, indent=2))
    return 0


def command_journal(args: argparse.Namespace) -> int:
    """只读留档；--reconcile 免费核对，不加载 AI 客户端、不发通知。"""
    journal = PredictionJournal(RUNTIME_DIR)
    if args.reconcile or args.import_chat_history:
        with operation_lock(RUNTIME_DIR):
            if args.import_chat_history:
                from dlt.journal_seed import import_chat_history
                import_chat_history(journal, load_draws(DATA_PATH))
            journal.reconcile(load_draws(DATA_PATH))
    print(json.dumps(journal.snapshot(page=args.page, page_size=args.page_size), ensure_ascii=False, indent=2))
    return 0


def command_notify(args: argparse.Namespace) -> int:
    """CLI：只发送已有有效预测；dry-run 只展示消息文本，均不调用 AI。"""
    _predict_func, profile = build_predict_function()
    prediction = cached_prediction(RUNTIME_DIR, load_draws(DATA_PATH), profile)
    if prediction is None:
        raise ValueError("没有有效预测缓存；notify 不会调用 AI，请先在管理页确认生成")
    if args.dry_run:
        formatter = format_prediction_text if notification_provider() == "qmsg" else format_prediction_markdown
        print(formatter(prediction))
        return 0
    results = {notifier.notification_id: notifier.send(prediction) for notifier in build_notifiers(required=True)}
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


def command_run_once(args: argparse.Namespace) -> int:
    """CLI：手动执行与定时器相同的一次完整周期。"""
    runner = build_runner(notifier_required=args.notify)
    result = runner.run(update=not args.no_update, notify=args.notify, force_notify=args.force_notify)
    output = {
        "target_issue": (result.get("prediction") or {}).get("target_issue"),
        "based_on_issue": (result.get("prediction") or {}).get("based_on_issue"),
        "notified": result["notified"],
        "notified_channels": result["notified_channels"],
        "ai": (result.get("prediction") or {}).get("ai"),
        "update": {key: value for key, value in (result.get("update") or {}).items() if key != "draws"},
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


def command_ai_check(args: argparse.Namespace) -> int:
    """CLI：严格 AI 生成或复用缓存；保存结果及次数，不更新开奖、不通知。"""
    selector, _configured_required = build_ai_selector()
    if selector is None:
        raise AIConfigError("AI 尚未启用：请先在 .env 中配置 AI_ENABLED=true 及模型参数")
    if not 100 <= args.candidates <= 5_000:
        raise ValueError("--candidates 必须在 100 到 5000 之间")

    # 连通性检查按当前AI模式执行；离线门控模式下显式检查传统AI重排。
    model_policy = prediction_policy()
    def checked_predict(draws):
        return generate_prediction(
            draws,
            candidate_count=args.candidates,
            ai_selector=selector,
            ai_required=True,
            model_policy=model_policy,
        )
    with operation_lock(RUNTIME_DIR):
        prediction = PredictionStore(RUNTIME_DIR, checked_predict, prediction_profile(selector, True, model_policy=model_policy)).generate(
            load_draws(DATA_PATH), manual_retry=getattr(args, "confirm_retry", False), locked=True)
    ai_status = prediction.get("ai")
    if not isinstance(ai_status, dict) or not ai_status.get("used") or ai_status.get("status") not in {"selected", "seeded"}:
        raise AISelectionError("AI 连通性检查未通过")
    print(
        json.dumps(
            {
                "ok": True,
                "model": ai_status.get("model"),
                "target_issue": prediction.get("target_issue"),
                "used": ai_status.get("used"),
                "status": ai_status.get("status"),
                "recommendation_count": len(prediction.get("recommendations", [])),
                "notice": "AI 结果已生成或复用缓存；本命令没有发送任何通知，结果已保存以避免重复付费。",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def command_doctor(args: argparse.Namespace) -> int:
    """CLI：在不联网、不发消息的前提下检查部署所需配置。"""
    report = build_doctor_report()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.deployment:
        return 0 if report["deployment_ready"] else 1
    return 0 if report["ok"] else 1


def command_gold_update(_args: argparse.Namespace) -> int:
    """只采集黄金已收盘日线，不调用 AI、开奖生成或通知。"""
    collector = build_gold_history_collector()
    if collector is None:
        raise ValueError("请配置数据库并启用 GOLD_HISTORY_ENABLED")
    collector.check_schema()
    result = collector.run(force=True)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['status'] == 'success' else 1


def command_serve(args: argparse.Namespace) -> int:
    """CLI：启动网页/API，并按参数决定是否同时启动定时器。"""
    # 启用调度器就必须配置通知渠道，避免服务看似正常运行、实际无人收到消息。
    _log_level()
    from dlt.database import connection
    with connection() as db:
        db.execute("SELECT id FROM dlt_predictions LIMIT 0")
        db.execute("SELECT name FROM gold_hourly_settings LIMIT 0")
    load_draws(DATA_PATH)
    gold_only = getattr(args, "gold_history_only", False)
    scheduler_enabled = not args.no_scheduler and not gold_only
    predict_func, profile = build_predict_function()
    runner = build_runner(notifier_required=scheduler_enabled, predict_func=predict_func)
    gold, gold_hourly = build_gold(scheduler_enabled=scheduler_enabled)
    gold_dsn = (os.getenv("GOLD_DATABASE_URL", "").strip() or os.getenv("DLT_DATABASE_URL", "").strip())
    gold_history = GoldHistoryStore(gold_dsn) if gold_dsn else None
    controller = None
    if getattr(args, "admin_port", 8010):
        def restart_project():
            with operation_lock(RUNTIME_DIR):
                os.execv(sys.executable, [sys.executable, *sys.argv])
        controller = AdminController(runner, admin_token(RUNTIME_DIR), restart_project)
    history_collector = build_gold_history_collector() if not args.no_scheduler else None
    if gold_only and history_collector is None:
        raise ValueError("黄金历史采集未启用")
    if history_collector:
        history_collector.check_schema()
    if scheduler_enabled:
        try:
            runner.startup(uuid.uuid4().hex)
        except Exception as exc:
            LOG.warning("启动通知未完成（%s），未调用 AI", type(exc).__name__)
    scheduler = start_scheduler(runner) if scheduler_enabled else None
    gold_scheduler = start_gold_scheduler(gold_hourly) if gold_hourly else None
    history_scheduler = history_collector.start() if history_collector else None
    active_policy = prediction_policy()
    try:
        serve(
            host=args.host,
            port=args.port,
            data_path=DATA_PATH,
            runtime_dir=RUNTIME_DIR,
            web_root=WEB_ROOT,
            predict_func=predict_func,
            prediction_profile=profile,
            service_status=lambda: {
                "ai_enabled": active_policy == "ai_seeded" and _env_flag("AI_ENABLED"),
                "ai_required": active_policy == "ai_seeded",
                "prediction_policy": active_policy,
                "scheduler_enabled": scheduler_enabled,
                "scheduler_alive": scheduler.is_alive() if scheduler else False,
                "gold_enabled": gold is not None,
                "gold_history_enabled": gold_history is not None,
                "gold_notify_enabled": gold_hourly is not None,
                "gold_scheduler_alive": gold_scheduler.is_alive() if gold_scheduler else False,
                "gold_history_auto_update": history_collector is not None,
                "gold_history_scheduler_alive": history_scheduler.is_alive() if history_scheduler else False,
                "gold_history_collection": history_collector.last_result if history_collector else None,
            },
            admin_controller=controller,
            admin_port=getattr(args, "admin_port", 8010),
            gold=gold,
            gold_history=gold_history,
        )
    finally:
        if history_collector:
            history_collector.stop_event.set()
            history_scheduler.join(30)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """声明所有子命令和参数，argparse 会自动生成 --help。"""
    parser = argparse.ArgumentParser(description="大乐透历史数据、候选推荐和通知服务")
    subparsers = parser.add_subparsers(dest="command", required=True)

    update_parser = subparsers.add_parser("update", help="增量更新历史开奖数据")
    update_parser.set_defaults(handler=command_update)
    gold_update_parser = subparsers.add_parser("gold-update", help="补齐黄金已收盘日线，不调用 AI 或通知")
    gold_update_parser.set_defaults(handler=command_gold_update)

    predict_parser = subparsers.add_parser("predict", help="生成并保存下一期候选")
    predict_parser.set_defaults(handler=command_predict)

    journal_parser = subparsers.add_parser("journal", help="查看预测留档及逐注复盘（不调用AI）")
    journal_parser.add_argument("--reconcile", action="store_true", help="用本地开奖免费核对并生成复盘")
    journal_parser.add_argument("--import-chat-history", action="store_true", help="显式补录本项目聊天已给出的26123和26125三注，排除事前成绩")
    journal_parser.add_argument("--page", type=int, default=1)
    journal_parser.add_argument("--page-size", type=int, default=10)
    journal_parser.set_defaults(handler=command_journal)

    notify_parser = subparsers.add_parser("notify", help="通过已配置渠道发送当前候选")
    notify_parser.add_argument("--dry-run", action="store_true", help="只打印消息，不发送")
    notify_parser.set_defaults(handler=command_notify)

    run_parser = subparsers.add_parser("run-once", help="手动执行一次自动化周期")
    run_parser.add_argument("--no-update", action="store_true", help="跳过开奖数据更新")
    run_parser.add_argument("--notify", action="store_true", help="发送通知")
    run_parser.add_argument("--force-notify", action="store_true", help="即使本期已发送也再次通知")
    run_parser.set_defaults(handler=command_run_once)

    ai_check_parser = subparsers.add_parser("ai-check", help="真实调用一次 AI，安全检查配置和候选重排")
    ai_check_parser.add_argument("--candidates", type=int, default=300, help="每种策略的本地候选抽样次数")
    ai_check_parser.add_argument("--confirm-retry", action="store_true", help="确认付费重试，受冷却和每期三次上限约束")
    ai_check_parser.set_defaults(handler=command_ai_check)

    doctor_parser = subparsers.add_parser("doctor", help="离线检查数据、AI、通知、时区和部署就绪状态")
    doctor_parser.add_argument("--deployment", action="store_true", help="要求 AI 严格模式和通知渠道均已配置")
    doctor_parser.set_defaults(handler=command_doctor)

    serve_parser = subparsers.add_parser("serve", help="启动网页、API 和定时任务")
    serve_parser.add_argument("--host", default=os.getenv("DLT_HOST", "127.0.0.1"))
    serve_parser.add_argument("--port", type=_port, default=os.getenv("DLT_PORT", "8000"))
    scheduler_flags = serve_parser.add_mutually_exclusive_group()
    scheduler_flags.add_argument("--no-scheduler", action="store_true", help="只启动 Web，不运行定时任务")
    scheduler_flags.add_argument("--gold-history-only", action="store_true", help="仅启用黄金历史采集，不运行 AI/通知定时任务")
    serve_parser.add_argument("--admin-port", type=lambda value: 0 if value == "0" else _port(value), default=8010, help="SSH管理端口，0为禁用")
    serve_parser.set_defaults(handler=command_serve)
    return parser


def main() -> int:
    """程序入口：读取配置、初始化日志、解析命令并统一处理可预期错误。"""
    load_env_file()
    # 先提供可用日志，让 doctor 能报告错误日志配置，而不是启动即 traceback。
    try:
        log_level = _log_level()
    except ValueError:
        log_level = "INFO"
    logging.basicConfig(level=log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args()
    try:
        return args.handler(args)
    except (ValueError, OSError, RuntimeError, psycopg.Error) as exc:
        LOG.error("操作失败（%s）；请检查配置和数据库连接", type(exc).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
