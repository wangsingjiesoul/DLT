"""只用于 SSH 管理端口的有限管理 API；绝不执行用户提供的命令。"""

from __future__ import annotations

import hmac
import json
import secrets
import threading
import time
from http import HTTPStatus
from urllib.parse import urlsplit

from .data import load_draws
from .runtime import GenerationBlocked, OperationBusy, operation_lock, read_state


def admin_token(runtime_dir):
    """令牌只在数据卷内生成，不需要改写用户的 .env。"""
    runtime_dir.mkdir(parents=True, exist_ok=True)
    path = runtime_dir / "admin_token"
    with operation_lock(runtime_dir):
        if not path.exists():
            # x + 0600，既不覆盖旧令牌，也不让其他系统用户读取。
            import os
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="ascii") as target:
                target.write(secrets.token_urlsafe(32))
        token = path.read_text(encoding="ascii").strip()
        if len(token) < 32:
            raise ValueError("管理令牌文件无效")
        return token


class AdminController:
    def __init__(self, runner, token, restart):
        self.runner = runner
        self.token = token
        self.restart = restart
        self.restarting = runner.restarting
        self.failures = []
        self.auth_lock = threading.Lock()

    def _restart_project(self):
        try:
            self.restart()
        except Exception:
            # exec 失败时恢复可操作状态；不记录底层异常，避免意外泄露配置。
            self.restarting.clear()
            self.runner._status("restart_failed", "项目重启失败，请在服务器查看进程；未调用 AI")

    def handle(self, handler, *, head_only=False):
        path = urlsplit(handler.path).path
        host = handler.headers.get("Host", "")
        host_name = host.split(":", 1)[0]
        origin = handler.headers.get("Origin")
        # 防 DNS rebinding、跨站请求和从远端主机误访问管理服务。
        if host_name not in {"127.0.0.1", "localhost"} or (origin is not None and origin != f"http://{host}"):
            handler._send_json({"error": "管理页仅允许通过本机 SSH 隧道同源访问"}, HTTPStatus.FORBIDDEN, head_only=head_only)
            return
        with self.auth_lock:
            now = time.monotonic()
            self.failures = [value for value in self.failures if now - value < 60]
            if len(self.failures) >= 10:
                handler._send_json({"error": "鉴权尝试过多，请一分钟后再试"}, HTTPStatus.TOO_MANY_REQUESTS, head_only=head_only)
                return
            supplied = handler.headers.get("X-Admin-Token", "")
            if not hmac.compare_digest(supplied.encode(), self.token.encode()):
                self.failures.append(now)
                handler._send_json({"error": "管理令牌不正确"}, HTTPStatus.UNAUTHORIZED, head_only=head_only)
                return
        try:
            if handler.command in {"GET", "HEAD"} and path == "/api/admin/status":
                draws = load_draws(self.runner.data_path)
                state = read_state(self.runner.status_path)
                ledger = read_state(self.runner.runtime_dir / "ai_attempts.json")
                events = read_state(self.runner.runtime_dir / "notification_events.json")
                handler._send_json({"latest_draw": draws[0], "state": state, "attempt": ledger.get(draws[0]["issue"], {}),
                                    "notification_failures": sum(bool(event.get("last_error")) and not event.get("obsolete", False) for event in events.values()),
                                    "max_attempts": 3, "restart_pending": self.restarting.is_set()}, head_only=head_only)
                return
            if handler.command != "POST":
                handler._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND, head_only=head_only)
                return
            restarting = self.restarting.is_set()
            if handler.headers.get("Transfer-Encoding") or handler.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise ValueError("仅接受固定长度 JSON 请求")
            length = int(handler.headers.get("Content-Length", "0"))
            if not 1 <= length <= 4096:
                raise ValueError("请求长度必须在 1 至 4096 字节")
            handler.connection.settimeout(5)
            # Closing with unread POST data can reset the connection before the client receives 409.
            body = handler.rfile.read(length)
            if restarting or self.restarting.is_set():
                raise OperationBusy("服务正在重启，不接受新的操作")
            if len(body) != length:
                raise ValueError("请求内容不完整")
            value = json.loads(body)
            if not isinstance(value, dict):
                raise ValueError("请求必须是 JSON 对象")
            if path == "/api/admin/draw":
                saved = self.runner.manual_draw(value.get("draw"), confirm_replace=value.get("confirm_replace") is True)
                result = {"message": "开奖已保存并尝试通知；未调用 AI。生成需要单独确认。", "draw": saved}
            elif path == "/api/admin/check":
                from datetime import date
                expected_date = value.get("expected_date")
                if not isinstance(expected_date, str):
                    raise ValueError("缺少检查日期")
                date.fromisoformat(expected_date)
                result = self.runner.run(update=True, notify=True, expected_latest_date=value.get("expected_date"), allow_generate=False)
                result = {"message": "已检查开奖和通知状态；未调用 AI", "fresh": result["fresh"]}
            elif path == "/api/admin/generate":
                if value.get("confirm_paid") is not True:
                    raise ValueError("必须明确确认本次可能产生 AI 费用")
                self.runner.run(update=False, notify=True, manual_retry=True)
                result = {"message": "已生成/复用预测并尝试推送；刷新状态查看结果"}
            elif path == "/api/admin/reconcile":
                report = self.runner.reconcile()
                result = {"message": f"免费核对完成，新增 {report['new_evaluations']} 条评估；未调用AI、未发送通知。", **report}
            elif path == "/api/admin/restart":
                if value.get("confirm_restart") is not True:
                    raise ValueError("必须确认重启项目服务")
                with operation_lock(self.runner.runtime_dir):
                    self.restarting.set()
                handler._send_json({"message": "项目服务即将重启；保留 AI 记录，启动后发送缓存预测或状态提醒"}, HTTPStatus.ACCEPTED)
                timer = threading.Timer(0.5, self._restart_project)
                timer.daemon = True
                timer.start()
                return
            else:
                handler._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
                return
            handler._send_json(result)
        except (OperationBusy, GenerationBlocked) as exc:
            handler._send_json({"error": str(exc)}, HTTPStatus.CONFLICT, head_only=head_only)
        except (ValueError, TypeError, KeyError):
            handler._send_json({"error": "请求校验失败，请检查日期、期号、号码或确认选项"}, HTTPStatus.BAD_REQUEST, head_only=head_only)
        except Exception as exc:
            handler.log_message("admin operation failed (%s)", type(exc).__name__)
            handler._send_json({"error": "操作失败，未自动重试 AI；请检查任务状态"}, HTTPStatus.SERVICE_UNAVAILABLE, head_only=head_only)
