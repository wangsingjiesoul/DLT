"""大乐透开奖记录、预测缓存和复盘查询。"""

from __future__ import annotations

import math
from http import HTTPStatus
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs

from .ai import AISelectionError
from .data import load_draws
from .database import latest_draw_overview
from .journal import PredictionJournal
from .predictor import generate_prediction, prediction_profile
from .runtime import cached_prediction, read_state

DEFAULT_PREDICTION_PROFILE = prediction_profile()
DEFAULT_AI_FALLBACK_RETRY_SECONDS = 600


def history_page(draws: list[dict[str, Any]], *, page: int, page_size: int) -> dict[str, Any]:
    """返回历史数据的一页；调用方负责先把页码限制在安全范围内。"""
    if page < 1:
        raise ValueError("page must be at least 1")
    if not 1 <= page_size <= 100:
        raise ValueError("page_size must be between 1 and 100")
    total = len(draws)
    total_pages = max(1, math.ceil(total / page_size))
    start = (page - 1) * page_size
    return {
        "items": draws[start : start + page_size],
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": total_pages,
    }


def _read_prediction(
    data_path: Path,
    runtime_dir: Path,
    *,
    predict_func: Callable[[list[dict[str, Any]]], dict[str, Any]] = generate_prediction,
    expected_profile: str = DEFAULT_PREDICTION_PROFILE,
    fallback_retry_seconds: int = DEFAULT_AI_FALLBACK_RETRY_SECONDS,
) -> dict[str, Any] | None:
    """兼容旧函数签名，但只读有效缓存；保留的预测/冷却参数不再执行。"""
    return cached_prediction(runtime_dir, load_draws(data_path), expected_profile)


def handle(handler, parsed, *, data_path, runtime_dir, expected_profile, admin, head_only):
    if parsed.path == "/api/status":
        try:
            state = read_state(runtime_dir / "service_state.json")
        except RuntimeError:
            state = {"message": "数据库状态不可用，已闭锁生成"}
        handler._send_json({"status": state.get("status", "idle"), "message": state.get("message", "网页只读取保存结果，不调用 AI"),
                         "admin_port": admin is not None}, head_only=head_only)
        return
    if parsed.path == "/api/journal":
        query = parse_qs(parsed.query)
        try:
            page = int(query.get("page", ["1"])[0])
            size = int(query.get("page_size", ["10"])[0])
            payload = PredictionJournal(runtime_dir).snapshot(page=page, page_size=size)
        except ValueError:
            handler._send_json({"error": "页码至少为1，每页1至100条"}, HTTPStatus.BAD_REQUEST, head_only=head_only)
            return
        except RuntimeError:
            handler._send_json({"error": "预测账本不可用，请检查备份和权限；未调用AI"}, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
            return
        handler._send_json(payload, head_only=head_only)
        return
    if parsed.path == "/api/prediction":
        try:
            # 公网 GET/HEAD 永远只读；不能由刷新或爬虫触发付费生成。
            prediction = _read_prediction(data_path, runtime_dir, expected_profile=expected_profile)
            if prediction is None:
                handler._send_json({"code": "prediction_pending", "error": "暂无与当前开奖匹配的已保存预测；本次访问未调用 AI。请等待任务或管理员手动生成。"}, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
                return
        except Exception as exc:
            # 只记录异常类型，不把任意上游响应、凭证、路径或异常链暴露到日志/API。
            handler.log_message("prediction unavailable (%s)", type(exc).__name__)
            if isinstance(exc, AISelectionError):
                payload = {"code": "ai_unavailable", "error": "AI 生成或号码校验失败，本次未生成方案；请检查 AI 服务或稍后重试。"}
            else:
                payload = {"code": "prediction_unavailable", "error": "预测暂不可用，请检查数据库连接和表权限。"}
            handler._send_json(payload, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
            return
        handler._send_json(prediction, head_only=head_only)
        return
    if parsed.path == "/api/history/overview":
        try:
            draw = latest_draw_overview()
        except Exception as exc:
            handler.log_message("draw overview unavailable (%s)", type(exc).__name__)
            handler._send_json({"error": "开奖摘要暂不可用"}, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
            return
        handler._send_json({"draw": draw}, head_only=head_only)
        return
    if parsed.path == "/api/history":
        query = parse_qs(parsed.query)
        try:
            page = int(query.get("page", ["1"])[0])
            page_size = int(query.get("page_size", ["30"])[0])
            if page < 1 or not 1 <= page_size <= 100:
                raise ValueError
        except ValueError:
            handler._send_json(
                {"error": "page must be >= 1 and page_size must be between 1 and 100"},
                HTTPStatus.BAD_REQUEST,
                head_only=head_only,
            )
            return
        handler._send_json(history_page(load_draws(data_path), page=page, page_size=page_size), head_only=head_only)
        return
    if parsed.path == "/api/history/latest":
        query = parse_qs(parsed.query)
        try:
            limit = max(1, min(100, int(query.get("limit", ["10"])[0])))
        except ValueError:
            handler._send_json({"error": "limit must be an integer"}, HTTPStatus.BAD_REQUEST, head_only=head_only)
            return
        handler._send_json(load_draws(data_path)[:limit], head_only=head_only)
        return
    handler._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND, head_only=head_only)
