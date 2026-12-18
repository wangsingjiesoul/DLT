"""不依赖第三方框架的只读 Web 页面与 JSON API。"""

from __future__ import annotations

import json
import math
import mimetypes
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit

from .ai import AISelectionError
from .data import load_draws
from .database import latest_draw_overview
from .predictor import generate_prediction, prediction_profile
from .runtime import cached_prediction, read_state
from .journal import PredictionJournal
from .gold import GoldError
from .gold_history import GoldHistoryError, HistoryQuery


# 默认值对应“未启用 AI”的统计模式；主程序启用 AI 后会显式传入另一个标识。
DEFAULT_PREDICTION_PROFILE = prediction_profile()
DEFAULT_AI_FALLBACK_RETRY_SECONDS = 600

def security_headers(*, fluxword: bool = False) -> list[tuple[str, str]]:
    """返回每个响应都要携带的浏览器安全头。"""
    policy = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'none'"
    if fluxword:
        policy = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'"
    return [
        ("Content-Security-Policy", policy),
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Referrer-Policy", "no-referrer"),
        ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
        ("Cache-Control", "no-store"),
    ]


def resolve_static_path(web_root: Path, request_path: str) -> Path | None:
    """解析页面与资源；FluxWord 使用独立目录，拒绝目录穿越。"""
    path = unquote(request_path).split("?", 1)[0]
    if "\\" in path or "\x00" in path or any(part in {".", ".."} for part in path.split("/")):
        return None
    pages = {"/": "home/index.html", "/index.html": "home/index.html",
             "/flux-exam/": "flux-exam/index.html",
             "/dlt/": "index.html", "/dlt/index.html": "index.html",
             "/gold/": "gold.html", "/gold/index.html": "gold.html"}
    relative = pages.get(path)
    if path.startswith("/flux-exam/") and path != "/flux-exam/":
        if path.removeprefix("/flux-exam/") not in {"index.html", "app.js", "training.js", "style.css", "training.css", "icons.svg"}:
            return None
        relative = path.lstrip("/")
    elif path in {"/flux-word/", "/flux-word/index.html"}:
        relative = "flux-word/index.html"
    elif path.startswith("/flux-word/"):
        asset = path.removeprefix("/flux-word/")
        if not asset.startswith(("assets/", "icons/")):
            return None
        relative = "flux-word/" + asset
    if relative is None:
        # 子页面资源各有命名空间，避免首页和 DLT 的 app.js 相互覆盖。
        for prefix, assets in (
            ("/dlt/", {"styles.css", "app.js", "journal.js", "admin.js", "favicon.svg", "favicon.ico"}),
            ("/gold/", {"styles.css", "gold.js", "gold-history.js", "favicon.svg", "favicon.ico"}),
        ):
            if path.startswith(prefix):
                relative = path[len(prefix):]
                if relative not in assets:
                    return None
                break
        else:
            # 保留原根路径资源，兼容已打开的旧页面及本机管理页。
            relative = path.lstrip("/")
    candidate = (web_root / relative).resolve()
    root = web_root.resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    if not candidate.is_file():
        return None
    return candidate


def health_payload(draws: list[dict[str, Any]], service_status: dict[str, bool] | None = None) -> dict[str, Any]:
    """组合数据健康信息和主程序注入的非敏感运行模式。"""
    value: dict[str, Any] = {"status": "ok", "draw_count": len(draws), "latest_issue": draws[0]["issue"]}
    value.update(service_status or {})
    if value.get("scheduler_enabled") and value.get("scheduler_alive") is False:
        value["status"] = "degraded"
    if value.get("gold_notify_enabled") and value.get("gold_scheduler_alive") is False:
        value["status"] = "degraded"
    if value.get("gold_history_auto_update") and value.get("gold_history_scheduler_alive") is False:
        value["status"] = "degraded"
    return value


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


def create_handler(
    *,
    data_path: Path,
    runtime_dir: Path,
    web_root: Path,
    predict_func: Callable[[list[dict[str, Any]]], dict[str, Any]] = generate_prediction,
    expected_profile: str = DEFAULT_PREDICTION_PROFILE,
    service_status: dict[str, bool] | Callable[[], dict[str, bool]] | None = None,
    admin=None,
    gold=None,
    gold_history=None,
):
    """创建绑定项目路径和预测函数的请求处理器类。"""
    class Handler(BaseHTTPRequestHandler):
        server_version = "DLTService/0.7.0"
        sys_version = ""

        def version_string(self) -> str:
            """隐藏默认 Python 版本，减少无必要的服务端信息暴露。"""
            return self.server_version

        def log_message(self, format_string: str, *args: Any) -> None:
            print(f"[web] {self.address_string()} {format_string % args}")

        def _headers(self, status: HTTPStatus, content_type: str, length: int) -> None:
            """统一写入状态码、内容类型、长度和安全响应头。"""
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            for key, value in security_headers(fluxword=urlsplit(self.path).path.startswith('/flux-word/')):
                self.send_header(key, value)
            self.end_headers()

        def _send_bytes(self, body: bytes, content_type: str, status: HTTPStatus = HTTPStatus.OK, *, head_only: bool = False) -> None:
            """发送二进制响应；HEAD 请求只返回头，不发送正文。"""
            self._headers(status, content_type, len(body))
            if not head_only:
                self.wfile.write(body)

        def _send_json(self, value: Any, status: HTTPStatus = HTTPStatus.OK, *, head_only: bool = False) -> None:
            """把 Python 对象编码成 UTF-8 JSON 响应。"""
            body = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
            self._send_bytes(body, "application/json; charset=utf-8", status, head_only=head_only)

        def _handle(self, *, head_only: bool = False) -> None:
            """按路径分派健康检查、预测、历史数据和静态资源请求。"""
            parsed = urlsplit(self.path)
            if parsed.path == "/api/version":
                import hashlib
                root = web_root.parent
                result = {"module": "dlt", "release": "development"}
                marker = root / "RELEASE-CODE.sha256"
                if marker.is_file():
                    result["release"] = hashlib.sha256(marker.read_bytes()).hexdigest()
                manifest = root / "integrations/fluxword/source-manifest.json"
                if manifest.is_file():
                    result["fluxwordSourceManifest"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
                self._send_json(result, head_only=head_only)
                return
            redirects = {"/dlt": "/dlt/", "/gold": "/gold/", "/flux-word": "/flux-word/",
                         "/flux-exam": "/flux-exam/",
                         "/gold.html": "/gold/", "/dlt/gold.html": "/gold/"}
            if parsed.path in redirects:
                self.send_response(HTTPStatus.PERMANENT_REDIRECT)
                # 目标只来自固定表，不反射请求 URL 或 Host。
                self.send_header("Location", redirects[parsed.path])
                self.send_header("Content-Length", "0")
                for key, value in security_headers():
                    self.send_header(key, value)
                self.end_headers()
                return
            if parsed.path in {"/api/gold/history", "/api/gold/history/series"}:
                series = parsed.path.endswith("/series")
                try:
                    query = HistoryQuery.parse(parsed.query, series=series)
                except ValueError as exc:
                    self._send_json({"code": "gold_history_invalid_query", "error": str(exc)}, HTTPStatus.BAD_REQUEST, head_only=head_only)
                    return
                if gold_history is None:
                    self._send_json({"code": "gold_history_disabled", "error": "历史行情尚未启用，请联系管理员配置历史数据服务"}, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
                    return
                if head_only:
                    self._headers(HTTPStatus.OK, "application/json; charset=utf-8", 0)
                    return
                try:
                    payload = gold_history.fetch(query, series=series)
                except GoldHistoryError as exc:
                    self._send_json({"code": exc.code, "error": str(exc)}, HTTPStatus(exc.status))
                    return
                except Exception as exc:
                    self.log_message("gold history unavailable (%s)", type(exc).__name__)
                    self._send_json({"code": "gold_history_unavailable", "error": "历史金价暂不可用，请稍后重试"}, HTTPStatus.SERVICE_UNAVAILABLE)
                    return
                self._send_json(payload)
                return
            if parsed.path == "/api/gold":
                if gold is None:
                    self._send_json({"code": "gold_disabled", "error": "金价功能尚未配置"}, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
                    return
                if head_only:
                    self._headers(HTTPStatus.OK, "application/json; charset=utf-8", 0)
                    return
                try:
                    quote = gold.fetch()
                except GoldError as exc:
                    self._send_json({"code": exc.code, "error": str(exc)}, HTTPStatus(exc.status))
                    return
                except Exception as exc:
                    self.log_message("gold unavailable (%s)", type(exc).__name__)
                    self._send_json({"code": "gold_unavailable", "error": "金价服务暂不可用，请稍后刷新"}, HTTPStatus.BAD_GATEWAY)
                    return
                self._send_json(quote)
                return
            if parsed.path.startswith("/api/admin/"):
                if admin is None:
                    self._send_json({"error": "管理接口只在 SSH 管理端口可用"}, HTTPStatus.NOT_FOUND, head_only=head_only)
                else:
                    admin.handle(self, head_only=head_only)
                return
            if parsed.path == "/api/status":
                try:
                    state = read_state(runtime_dir / "service_state.json")
                except RuntimeError:
                    state = {"message": "数据库状态不可用，已闭锁生成"}
                self._send_json({"status": state.get("status", "idle"), "message": state.get("message", "网页只读取保存结果，不调用 AI"),
                                 "admin_port": admin is not None}, head_only=head_only)
                return
            if parsed.path == "/api/journal":
                query = parse_qs(parsed.query)
                try:
                    page = int(query.get("page", ["1"])[0])
                    size = int(query.get("page_size", ["10"])[0])
                    payload = PredictionJournal(runtime_dir).snapshot(page=page, page_size=size)
                except ValueError:
                    self._send_json({"error": "页码至少为1，每页1至100条"}, HTTPStatus.BAD_REQUEST, head_only=head_only)
                    return
                except RuntimeError:
                    self._send_json({"error": "预测账本不可用，请检查备份和权限；未调用AI"}, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
                    return
                self._send_json(payload, head_only=head_only)
                return
            if parsed.path == "/api/health":
                draws = load_draws(data_path)
                status = service_status() if callable(service_status) else service_status
                payload = health_payload(draws, status)
                code = HTTPStatus.OK if payload["status"] == "ok" else HTTPStatus.SERVICE_UNAVAILABLE
                self._send_json(payload, code, head_only=head_only)
                return
            if parsed.path == "/api/prediction":
                try:
                    # 公网 GET/HEAD 永远只读；不能由刷新或爬虫触发付费生成。
                    prediction = _read_prediction(data_path, runtime_dir, expected_profile=expected_profile)
                    if prediction is None:
                        self._send_json({"code": "prediction_pending", "error": "暂无与当前开奖匹配的已保存预测；本次访问未调用 AI。请等待任务或管理员手动生成。"}, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
                        return
                except Exception as exc:
                    # 只记录异常类型，不把任意上游响应、凭证、路径或异常链暴露到日志/API。
                    self.log_message("prediction unavailable (%s)", type(exc).__name__)
                    if isinstance(exc, AISelectionError):
                        payload = {"code": "ai_unavailable", "error": "AI 生成或号码校验失败，本次未生成方案；请检查 AI 服务或稍后重试。"}
                    else:
                        payload = {"code": "prediction_unavailable", "error": "预测暂不可用，请检查数据库连接和表权限。"}
                    self._send_json(payload, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
                    return
                self._send_json(prediction, head_only=head_only)
                return
            if parsed.path == "/api/history/overview":
                try:
                    draw = latest_draw_overview()
                except Exception as exc:
                    self.log_message("draw overview unavailable (%s)", type(exc).__name__)
                    self._send_json({"error": "开奖摘要暂不可用"}, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
                    return
                self._send_json({"draw": draw}, head_only=head_only)
                return
            if parsed.path == "/api/history":
                query = parse_qs(parsed.query)
                try:
                    page = int(query.get("page", ["1"])[0])
                    page_size = int(query.get("page_size", ["30"])[0])
                    if page < 1 or not 1 <= page_size <= 100:
                        raise ValueError
                except ValueError:
                    self._send_json(
                        {"error": "page must be >= 1 and page_size must be between 1 and 100"},
                        HTTPStatus.BAD_REQUEST,
                        head_only=head_only,
                    )
                    return
                self._send_json(history_page(load_draws(data_path), page=page, page_size=page_size), head_only=head_only)
                return
            if parsed.path == "/api/history/latest":
                query = parse_qs(parsed.query)
                try:
                    limit = max(1, min(100, int(query.get("limit", ["10"])[0])))
                except ValueError:
                    self._send_json({"error": "limit must be an integer"}, HTTPStatus.BAD_REQUEST, head_only=head_only)
                    return
                self._send_json(load_draws(data_path)[:limit], head_only=head_only)
                return
            if parsed.path.startswith("/api/"):
                self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND, head_only=head_only)
                return

            static_path = resolve_static_path(web_root, parsed.path)
            if static_path is None:
                self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND, head_only=head_only)
                return
            content_type = mimetypes.guess_type(static_path.name)[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type in {"application/javascript", "image/svg+xml"}:
                content_type += "; charset=utf-8"
            self._send_bytes(static_path.read_bytes(), content_type, head_only=head_only)

        def _safe_handle(self, *, head_only=False):
            try:
                self._handle(head_only=head_only)
            except Exception as exc:
                self.log_message("request unavailable (%s)", type(exc).__name__)
                self._send_json({"code":"database_unavailable","error":"数据库暂不可用，请检查服务连接；本次访问未调用 AI"},
                                HTTPStatus.SERVICE_UNAVAILABLE,head_only=head_only)

        def do_GET(self) -> None:  # noqa: N802
            self._safe_handle()

        def do_HEAD(self) -> None:  # noqa: N802
            self._safe_handle(head_only=True)

        def do_POST(self) -> None:  # noqa: N802
            if admin is not None and urlsplit(self.path).path.startswith("/api/admin/"):
                admin.handle(self)
                return
            self._send_json({"error": "method not allowed"}, HTTPStatus.METHOD_NOT_ALLOWED)

    return Handler


def serve(
    *,
    host: str,
    port: int,
    data_path: Path,
    runtime_dir: Path,
    web_root: Path,
    predict_func: Callable[[list[dict[str, Any]]], dict[str, Any]] = generate_prediction,
    prediction_profile: str = DEFAULT_PREDICTION_PROFILE,
    service_status: dict[str, bool] | Callable[[], dict[str, bool]] | None = None,
    admin_controller=None,
    admin_port: int = 8010,
    gold=None,
    gold_history=None,
) -> None:
    """启动多线程只读 HTTP 服务；预测函数由主程序按 AI 配置注入。"""
    handler = create_handler(
        data_path=data_path,
        runtime_dir=runtime_dir,
        web_root=web_root,
        predict_func=predict_func,
        expected_profile=prediction_profile,
        service_status=service_status,
        gold=gold,
        gold_history=gold_history,
    )
    server = ThreadingHTTPServer((host, port), handler)
    admin_server = None
    if admin_controller is not None and admin_port:
        admin_handler = create_handler(data_path=data_path, runtime_dir=runtime_dir, web_root=web_root,
                                       expected_profile=prediction_profile, service_status=service_status, admin=admin_controller, gold=gold, gold_history=gold_history)
        import os
        admin_host = "0.0.0.0" if os.getenv("DLT_IN_DOCKER") == "true" else "127.0.0.1"
        admin_server = ThreadingHTTPServer((admin_host, admin_port), admin_handler)
        threading.Thread(target=admin_server.serve_forever, daemon=True, name="dlt-admin").start()
    print(f"DLT service listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if admin_server is not None:
            admin_server.shutdown()
            admin_server.server_close()

