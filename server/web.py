"""不依赖第三方框架的只读 Web 页面与 JSON API。"""

from __future__ import annotations

import json
import mimetypes
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from modules.dlt.backend import api as draw_api
from modules.dlt.backend.data import load_draws
from modules.dlt.backend.predictor import generate_prediction
from modules.gold.backend import api as gold_api
from .site import REDIRECTS, resolve_static_path, security_headers

DEFAULT_PREDICTION_PROFILE = draw_api.DEFAULT_PREDICTION_PROFILE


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
                root = web_root
                result = {"module": "dlt", "release": "development"}
                marker = root / "RELEASE-CODE.sha256"
                if marker.is_file():
                    result["release"] = hashlib.sha256(marker.read_bytes()).hexdigest()
                manifest = root / "server/learning/source-manifest.json"
                if manifest.is_file():
                    result["fluxwordSourceManifest"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
                self._send_json(result, head_only=head_only)
                return
            if parsed.path in REDIRECTS:
                self.send_response(HTTPStatus.PERMANENT_REDIRECT)
                # 目标只来自固定表，不反射请求 URL 或 Host。
                self.send_header("Location", REDIRECTS[parsed.path])
                self.send_header("Content-Length", "0")
                for key, value in security_headers():
                    self.send_header(key, value)
                self.end_headers()
                return
            if parsed.path == "/api/gold" or parsed.path.startswith("/api/gold/"):
                gold_api.handle(self, parsed, gold=gold, gold_history=gold_history, head_only=head_only)
                return
            if parsed.path.startswith("/api/admin/"):
                if admin is None:
                    self._send_json({"error": "管理接口只在 SSH 管理端口可用"}, HTTPStatus.NOT_FOUND, head_only=head_only)
                else:
                    admin.handle(self, head_only=head_only)
                return
            if parsed.path == "/api/health":
                draws = load_draws(data_path)
                status = service_status() if callable(service_status) else service_status
                payload = health_payload(draws, status)
                code = HTTPStatus.OK if payload["status"] == "ok" else HTTPStatus.SERVICE_UNAVAILABLE
                self._send_json(payload, code, head_only=head_only)
                return
            if parsed.path.startswith("/api/"):
                draw_api.handle(self, parsed, data_path=data_path, runtime_dir=runtime_dir,
                                expected_profile=expected_profile, admin=admin, head_only=head_only)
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
