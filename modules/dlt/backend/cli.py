"""大乐透命令、预测和通知服务的组装。"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any, Callable

from server.config import ROOT, RUNTIME_DIR, env_flag
from .ai import AIConfigError, AISelectionError, OpenAICompatibleSelector
from .automation import AutomationRunner
from .data import load_draws
from .divination_time import record_divination_time
from .journal import PredictionJournal
from .notifier import (
    NotificationConfigError,
    PushPlusNotifier,
    QmsgNotifier,
    format_prediction_markdown,
    format_prediction_text,
)
from .predictor import generate_prediction, prediction_profile
from .runtime import PredictionStore, cached_prediction, operation_lock
from .updater import update_data

DATA_PATH = ROOT / "data" / "postgresql"
PredictFunction = Callable[[list[dict[str, Any]]], dict[str, Any]]


def build_ai_selector() -> tuple[OpenAICompatibleSelector | None, bool]:
    """从环境变量构造 AI 客户端；密钥只在内存中使用。"""
    enabled = env_flag("AI_ENABLED")
    required = env_flag("AI_REQUIRED")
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
                from .journal_seed import import_chat_history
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
