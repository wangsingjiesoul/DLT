"""SSH 管理 API：公网隔离、令牌、CSRF、确认、长度限制和无费用入口。"""

import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from modules.dlt.backend.admin import AdminController, admin_token
from modules.dlt.backend.automation import AutomationRunner
from modules.dlt.backend.database import save_draws, read_state
from tests.postgres_fixture import PostgresTestCase
from unittest.mock import patch
from server.web import create_handler
from tests.test_postgres_cutover import ROWS
from tests.fixtures import make_prediction


class AdminTests(PostgresTestCase):
    def test_journal_read_head_validation_corruption_and_free_reconcile(self):
        for _ in range(2):
            status, body = self.request("/api/journal", token=False)
            self.assertEqual(status, 200)
            self.assertEqual(body["total"], 0)
        path = self.runner.runtime_dir / "prediction_journal.sqlite3"
        self.assertFalse(path.exists())
        for query in ("?page=0", "?page_size=101", "?page=abc"):
            self.assertEqual(self.request("/api/journal" + query, token=False)[0], 400)
        with urlopen(Request(self.base + "/api/journal", method="HEAD"), timeout=60) as response:
            self.assertEqual(response.read(), b"")
        self.assertEqual(self.request("/api/admin/reconcile", {}, token=False)[0], 401)
        self.assertEqual(self.request("/api/admin/reconcile", {})[0], 200)
        self.predict.assert_not_called()
        with patch("modules.dlt.backend.api.PredictionJournal.snapshot",side_effect=RuntimeError("mock database unavailable")):
            status, body = self.request("/api/journal", token=False)
        self.assertEqual(status, 503)
        self.assertNotIn(str(path), json.dumps(body))

    def setUp(self):
        super().setUp()
        timer=patch("modules.dlt.backend.admin.threading.Timer"); timer.start();self.addCleanup(timer.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / "dlt.json"
        save_draws(ROWS)
        self.predict = Mock(return_value=make_prediction())
        self.runner = AutomationRunner(data_path=self.data, runtime_dir=self.root / "runtime",
                                       predict_func=self.predict, update_func=Mock(return_value={}))
        self.restart = Mock()
        self.token = admin_token(self.runner.runtime_dir)
        self.controller = AdminController(self.runner, self.token, self.restart)
        handler = create_handler(data_path=self.data, runtime_dir=self.runner.runtime_dir, web_root=Path("."), admin=self.controller)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        # Finish request threads before dropping their PostgreSQL schema.
        self.server.daemon_threads = False
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(3)
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, route, payload=None, *, token=True, **headers):
        if token:
            headers["X-Admin-Token"] = self.token
        if payload is not None:
            headers.setdefault("Content-Type", "application/json")
        req = Request(self.base + route, data=json.dumps(payload).encode() if payload is not None else None, headers=headers)
        try:
            # A full generation cycle crosses the SSH tunnel many times.
            response = urlopen(req, timeout=60)
        except HTTPError as error:
            response = error
        with response:
            return response.code, json.load(response)

    def test_no_token_or_cross_origin_cannot_read_or_mutate(self):
        self.assertEqual(self.request("/api/admin/status", token=False)[0], 401)
        self.assertEqual(self.request("/api/admin/restart", {"confirm_restart": True}, Origin="https://evil.example")[0], 403)
        self.assertEqual(self.request("/api/admin/status", Host="evil.example")[0], 403)
        self.restart.assert_not_called()
        self.predict.assert_not_called()

    def test_status_is_safe_and_does_not_generate(self):
        status, data = self.request("/api/admin/status")
        self.assertEqual(status, 200)
        self.assertEqual(data["max_attempts"], 3)
        self.assertNotIn(self.token, json.dumps(data))
        self.assertEqual(admin_token(self.runner.runtime_dir), self.token)
        self.predict.assert_not_called()

    def test_failed_restart_releases_gate_without_generation(self):
        self.restart.side_effect = OSError("exec unavailable")
        self.controller.restarting.set()
        self.controller._restart_project()
        self.assertFalse(self.controller.restarting.is_set())
        self.assertEqual(self.request("/api/admin/status")[1]["state"]["status"], "restart_failed")
        self.predict.assert_not_called()

    def test_manual_draw_saves_and_notifies_without_ai(self):
        value = {**ROWS[0], "back": ["01", "12"]}
        self.assertEqual(self.request("/api/admin/draw", {"draw": value})[0], 400)
        self.assertEqual(self.request("/api/admin/draw", {"draw": value, "confirm_replace": True})[0], 200)
        self.predict.assert_not_called()
        self.assertIn("26121",read_state(Path("manual_draws.json")))
        self.assertFalse(self.data.with_name("manual_draws.json").exists())

    def test_generate_requires_paid_confirmation_and_reuses_result(self):
        self.assertEqual(self.request("/api/admin/generate", {})[0], 400)
        self.assertEqual(self.request("/api/admin/generate", {"confirm_paid": True})[0], 200)
        self.assertEqual(self.request("/api/admin/generate", {"confirm_paid": True})[0], 200)
        self.assertEqual(self.predict.call_count, 1)

    def test_restart_confirmed_once_no_ai_and_busy_protection(self):
        self.assertEqual(self.request("/api/admin/restart", {})[0], 400)
        status, _ = self.request("/api/admin/restart", {"confirm_restart": True})
        self.assertEqual(status, 202)
        status, body = self.request("/api/admin/generate", {"confirm_paid": True})
        self.assertEqual(status, 409)
        self.assertIn("正在重启", body["error"])
        self.restart.assert_not_called()  # 回调延后，保证响应先到客户端。
        self.predict.assert_not_called()

    def test_restart_during_body_read_blocks_generation(self):
        payload = b'{"confirm_paid": true}'
        handler = Mock(command="POST", path="/api/admin/generate", headers={
            "Host": "localhost", "X-Admin-Token": self.token,
            "Content-Type": "application/json", "Content-Length": str(len(payload)),
        })

        def read(length):
            self.assertEqual(length, len(payload))
            self.controller.restarting.set()
            return payload

        handler.rfile.read.side_effect = read
        self.controller.handle(handler)
        self.assertEqual(handler._send_json.call_args.args[1], 409)
        self.predict.assert_not_called()

    def test_check_only_and_content_type_limit(self):
        self.assertEqual(self.request("/api/admin/check", {"expected_date": "2026-10-26"})[0], 200)
        self.predict.assert_not_called()
        self.assertEqual(self.request("/api/admin/check", {"a": "x" * 5000})[0], 400)
        self.assertEqual(self.request("/api/admin/check", {}, **{"Content-Type": "text/plain"})[0], 400)

    def test_public_handler_has_no_management_actions(self):
        public = create_handler(data_path=self.data, runtime_dir=self.runner.runtime_dir, web_root=Path("."))
        with ThreadingHTTPServer(("127.0.0.1", 0), public) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                req = Request(f"http://127.0.0.1:{server.server_port}/api/admin/restart", data=b"{}", headers={"X-Admin-Token": self.token})
                with self.assertRaises(HTTPError) as error:
                    urlopen(req, timeout=60)
                self.assertEqual(error.exception.code, 405)
                error.exception.close()
            finally:
                server.shutdown()
                thread.join(3)
        self.restart.assert_not_called()
