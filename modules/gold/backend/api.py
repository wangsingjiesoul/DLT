"""黄金实时报价和历史日线的只读接口。"""

from http import HTTPStatus

from .history import GoldHistoryError, HistoryQuery
from .quotes import GoldError


def handle(handler, parsed, *, gold, gold_history, head_only):
    if parsed.path in {"/api/gold/history", "/api/gold/history/series"}:
        series = parsed.path.endswith("/series")
        try:
            query = HistoryQuery.parse(parsed.query, series=series)
        except ValueError as exc:
            handler._send_json({"code": "gold_history_invalid_query", "error": str(exc)}, HTTPStatus.BAD_REQUEST, head_only=head_only)
            return
        if gold_history is None:
            handler._send_json({"code": "gold_history_disabled", "error": "历史行情尚未启用，请联系管理员配置历史数据服务"}, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
            return
        if head_only:
            handler._headers(HTTPStatus.OK, "application/json; charset=utf-8", 0)
            return
        try:
            payload = gold_history.fetch(query, series=series)
        except GoldHistoryError as exc:
            handler._send_json({"code": exc.code, "error": str(exc)}, HTTPStatus(exc.status))
            return
        except Exception as exc:
            handler.log_message("gold history unavailable (%s)", type(exc).__name__)
            handler._send_json({"code": "gold_history_unavailable", "error": "历史金价暂不可用，请稍后重试"}, HTTPStatus.SERVICE_UNAVAILABLE)
            return
        handler._send_json(payload)
        return
    if parsed.path == "/api/gold":
        if gold is None:
            handler._send_json({"code": "gold_disabled", "error": "金价功能尚未配置"}, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
            return
        if head_only:
            handler._headers(HTTPStatus.OK, "application/json; charset=utf-8", 0)
            return
        try:
            quote = gold.fetch()
        except GoldError as exc:
            handler._send_json({"code": exc.code, "error": str(exc)}, HTTPStatus(exc.status))
            return
        except Exception as exc:
            handler.log_message("gold unavailable (%s)", type(exc).__name__)
            handler._send_json({"code": "gold_unavailable", "error": "金价服务暂不可用，请稍后刷新"}, HTTPStatus.BAD_GATEWAY)
            return
        handler._send_json(quote)
        return
    handler._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND, head_only=head_only)
