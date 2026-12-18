"""统一站点命令行与服务启动入口。"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import uuid

import psycopg

from modules.dlt.backend.admin import AdminController, admin_token
from modules.dlt.backend.cli import (
    DATA_PATH, build_predict_function, build_runner, command_ai_check, command_journal,
    command_notify, command_predict, command_run_once, command_update, prediction_policy,
)
from modules.dlt.backend.data import load_draws
from modules.dlt.backend.runtime import operation_lock
from modules.dlt.backend.scheduler import start_scheduler
from modules.gold.backend.cli import build_gold, build_gold_history_collector, command_gold_update
from modules.gold.backend.history import GoldHistoryStore
from modules.gold.backend.quotes import start_gold_scheduler
from server.config import ROOT, RUNTIME_DIR, env_flag, load_env_file, log_level as _log_level, parse_port
from server.doctor import build_doctor_report, command_doctor
from server.web import serve

LOG = logging.getLogger("dlt")


def command_serve(args: argparse.Namespace) -> int:
    """CLI：启动网页/API，并按参数决定是否同时启动定时器。"""
    # 启用调度器就必须配置通知渠道，避免服务看似正常运行、实际无人收到消息。
    _log_level()
    from server.database import connection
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
            web_root=ROOT,
            predict_func=predict_func,
            prediction_profile=profile,
            service_status=lambda: {
                "ai_enabled": active_policy == "ai_seeded" and env_flag("AI_ENABLED"),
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
    serve_parser.add_argument("--port", type=parse_port, default=os.getenv("DLT_PORT", "8000"))
    scheduler_flags = serve_parser.add_mutually_exclusive_group()
    scheduler_flags.add_argument("--no-scheduler", action="store_true", help="只启动 Web，不运行定时任务")
    scheduler_flags.add_argument("--gold-history-only", action="store_true", help="仅启用黄金历史采集，不运行 AI/通知定时任务")
    serve_parser.add_argument("--admin-port", type=lambda value: 0 if value == "0" else parse_port(value), default=8010, help="SSH管理端口，0为禁用")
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
