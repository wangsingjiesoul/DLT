"""Draw scheduling and the retry policy shared with deployment checks."""

import logging
import os
import threading
from datetime import datetime, timedelta, timezone, tzinfo
from time import sleep
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .automation import AutomationRunner

LOG = logging.getLogger("dlt")


def schedule_config() -> tuple[int, int, set[int]]:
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


def retry_minutes() -> int:
    """读取开奖未更新时的重试间隔，并拒绝非整数配置。"""
    try:
        return max(1, int(os.getenv("DLT_SCHEDULE_RETRY_MINUTES", "10")))
    except ValueError as exc:
        raise ValueError("DLT_SCHEDULE_RETRY_MINUTES 必须是整数分钟") from exc


def load_timezone(name: str) -> tuple[tzinfo, str]:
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


def start_scheduler(runner: AutomationRunner) -> threading.Thread:
    """在后台线程中按北京时间触发更新；数据未发布时按间隔重试。"""
    hour, minute, weekdays = schedule_config()
    timezone_name = os.getenv("DLT_TIMEZONE", "Asia/Shanghai")
    schedule_timezone, _timezone_source = load_timezone(timezone_name)
    interval = retry_minutes()

    def loop() -> None:
        # 这些变量只存在内存中；真正的通知去重状态由 AutomationRunner 落盘。
        last_success_date = None
        last_attempt_at = None
        LOG.info(
            "自动任务已启用：星期 %s %02d:%02d %s，未更新时每 %s 分钟重试",
            sorted(weekdays), hour, minute, timezone_name, interval,
        )
        while True:
            now = datetime.now(schedule_timezone)
            after_start = (now.hour, now.minute) >= (hour, minute)
            retry_due = last_attempt_at is None or (now - last_attempt_at).total_seconds() >= interval * 60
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
