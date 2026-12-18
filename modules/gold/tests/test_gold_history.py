"""历史金价的参数边界、只读查询与 HTTP 行为；不加载真实 .env。"""

from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from modules.gold.backend.history import GoldHistoryError, GoldHistoryStore, HistoryQuery, _serialize
from server.web import create_handler


class QueryTests(unittest.TestCase):
    def test_defaults_and_inclusive_date_bounds(self):
        self.assertEqual(HistoryQuery.parse(""), HistoryQuery())
        query = HistoryQuery.parse("start_date=2026-02-01&end_date=2026-02-01&page=2&page_size=100&order=asc")
        self.assertEqual((query.start_date, query.end_date, query.page, query.page_size, query.order),
                         (date(2026, 2, 1), date(2026, 2, 1), 2, 100, "asc"))

    def test_invalid_queries_cannot_become_sql(self):
        for query in ["page=0", "page=-1", "page=1.1", "page=1000001", "page=", "page_size=101",
                      "page_size=0", "page=1&page=2", "order=desc;DROP+TABLE+x", "sort=close_price",
                      "start_date=2026-2-01", "end_date=2026-02-30", "start_date=20260201",
                      "start_date=2026-12-03&end_date=2026-12-02", "page=%EF%BC%91", "x=1&" * 11]:
            with self.subTest(query=query), self.assertRaises(ValueError):
                HistoryQuery.parse(query)
        with self.assertRaises(ValueError):
            HistoryQuery.parse("page=2", series=True)

    def test_decimal_null_and_timestamp_serialization(self):
        result = _serialize({"price": Decimal("123.456789"), "volume": None,
                             "trade_date": date(2026, 12, 3), "fetched_at": datetime(2026, 12, 3, tzinfo=timezone.utc)})
        self.assertEqual(result, {"price": "123.456789", "volume": None,
                                  "trade_date": "2026-12-03", "fetched_at": "2026-12-03T00:00:00+00:00"})


class StoreTests(unittest.TestCase):
    def cursor(self, connect):
        return connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value

    def test_query_binding_page_offset_read_only_and_precision(self):
        with patch("psycopg.connect") as connect:
            cur = self.cursor(connect)
            cur.fetchone.return_value = {"total": 3}
            cur.fetchall.return_value = [{"trade_date": date(2026, 12, 3), "close_price": Decimal("786.123456"), "volume_kg": None}]
            query = HistoryQuery.parse("start_date=2026-12-01&end_date=2026-12-03&page=2&page_size=2&order=asc")
            result = GoldHistoryStore("postgresql://private-user:private-secret@localhost/test").fetch(query)
            calls = cur.execute.call_args_list
            self.assertIn("READ ONLY", calls[0].args[0])
            self.assertIn("trade_date >= %s", calls[1].args[0])
            self.assertEqual(calls[1].args[1], ["AU9999-CNY-SPOT", date(2026, 12, 1), date(2026, 12, 3)])
            self.assertIn("ORDER BY trade_date ASC LIMIT %s OFFSET %s", calls[2].args[0])
            self.assertEqual(calls[2].args[1][-2:], [2, 2])
            self.assertEqual(result["total_pages"], 2)
            self.assertEqual(result["items"][0]["close_price"], "786.123456")
            self.assertIsNone(result["items"][0]["volume_kg"])
            self.assertIn("statement_timeout=5000", connect.call_args.kwargs["options"])

    def test_series_order_is_ascending_and_never_silently_truncated(self):
        with patch("psycopg.connect") as connect:
            cur = self.cursor(connect)
            cur.fetchall.return_value = []
            store = GoldHistoryStore("postgresql://localhost/test")
            self.assertEqual(store.fetch(HistoryQuery(), series=True)["total"], 0)
            self.assertIn("ORDER BY trade_date ASC LIMIT %s", cur.execute.call_args.args[0])
            self.assertIn("open_price", cur.execute.call_args.args[0])
            cur.fetchall.return_value = [{}] * 10001
            with self.assertRaises(GoldHistoryError) as caught:
                store.fetch(HistoryQuery(), series=True)
            self.assertEqual(caught.exception.code, "gold_history_range_too_large")

    def test_failed_connection_and_busy_slots_do_not_disclose_credentials(self):
        store = GoldHistoryStore("postgresql://private-user:private-secret@localhost/test")
        with patch("psycopg.connect", side_effect=RuntimeError("private-secret")):
            for _ in range(5):
                with self.assertRaises(GoldHistoryError) as caught:
                    store.fetch(HistoryQuery())
                self.assertNotIn("private", str(caught.exception))
        # 异常后仍释放名额；满载时不建立额外连接。
        for _ in range(4):
            store._slots.acquire()
        try:
            with patch("psycopg.connect") as connect, self.assertRaises(GoldHistoryError) as caught:
                store.fetch(HistoryQuery())
            self.assertEqual(caught.exception.status, 429)
            connect.assert_not_called()
        finally:
            for _ in range(4):
                store._slots.release()


@contextmanager
def api(store):
    with tempfile.TemporaryDirectory() as tmp:
        handler = create_handler(data_path=Path(tmp) / "missing.json", runtime_dir=Path(tmp),
                                 web_root=Path("."), gold_history=store)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                thread.join(3)


class HttpTests(unittest.TestCase):
    def test_page_series_and_head_do_not_call_quotes_or_ai(self):
        store = Mock()
        store.fetch.return_value = {"instrument": "AU9999-CNY-SPOT", "unit": "CNY/gram", "items": [],
                                    "page": 2, "page_size": 20, "total": 21, "total_pages": 2}
        with api(store) as base:
            with urlopen(Request(base + "/api/gold/history", method="HEAD")) as response:
                self.assertEqual(response.read(), b"")
            store.fetch.assert_not_called()
            with urlopen(base + "/api/gold/history?page=2") as response:
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(json.load(response)["page"], 2)
            self.assertEqual(store.fetch.call_args.args[0].page, 2)
            with urlopen(base + "/api/gold/history/series?start_date=2026-12-01"):
                pass
            self.assertTrue(store.fetch.call_args.kwargs["series"])
            self.assertEqual(store.fetch.call_args.args[0].start_date, date(2026, 12, 1))

    def test_disabled_invalid_and_safe_database_failure(self):
        with api(None) as base:
            with self.assertRaises(HTTPError) as caught:
                urlopen(base + "/api/gold/history")
            self.assertEqual(caught.exception.code, 503)
            with self.assertRaises(HTTPError) as caught:
                urlopen(base + "/api/gold/history?page_size=1000")
            self.assertEqual(caught.exception.code, 400)
        store = Mock()
        store.fetch.side_effect = RuntimeError("postgresql://private-password@example/db")
        with api(store) as base:
            with self.assertRaises(HTTPError) as caught:
                urlopen(base + "/api/gold/history")
            self.assertEqual(caught.exception.code, 503)
            self.assertNotIn("private-password", caught.exception.read().decode())
            with self.assertRaises(HTTPError) as caught:
                urlopen(base + "/api/gold/history/series?page=2")
            self.assertEqual(caught.exception.code, 400)


class MainConfigTests(unittest.TestCase):
    def test_serve_injects_optional_history_store_without_opening_database(self):
        import main
        import os
        from types import SimpleNamespace
        for dsn in ("", "postgresql://private-user:private-password@localhost/test"):
            with (patch.dict(os.environ, {"GOLD_DATABASE_URL": dsn, "PREDICTION_POLICY": "ai_seeded"}, clear=True),
                  patch("server.database.connection"), patch("main.load_draws",return_value=[{"issue":"26121"}]),
                  patch("main.build_predict_function", return_value=(Mock(), "profile")),
                  patch("main.build_runner"), patch("main.build_gold", return_value=(None, None)),
                  patch("main.serve") as serve, patch("psycopg.connect") as connect):
                result = main.command_serve(SimpleNamespace(no_scheduler=True, admin_port=0, host="127.0.0.1", port=0))
                self.assertEqual(result, 0)
                history = serve.call_args.kwargs["gold_history"]
                self.assertEqual(isinstance(history, GoldHistoryStore), bool(dsn))
                self.assertEqual(serve.call_args.kwargs["service_status"]()["gold_history_enabled"], bool(dsn))
                connect.assert_not_called()

    def test_doctor_reports_configuration_without_disclosing_or_connecting(self):
        import main
        import os
        with (tempfile.TemporaryDirectory() as tmp,
              patch.dict(os.environ, {"GOLD_DATABASE_URL": "postgresql://private-password@localhost/test", "PREDICTION_POLICY": "ai_seeded"}, clear=True),
              patch("psycopg.connect") as connect):
            report = main.build_doctor_report(runtime_dir=Path(tmp))
            self.assertTrue(report["gold_history"]["enabled"])
            self.assertFalse(report["gold_history"]["connection_checked"])
            self.assertNotIn("private-password", json.dumps(report))
            connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
