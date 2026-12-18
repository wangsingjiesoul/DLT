"""金价服务的安全边界、小时去重、微信配置与 HTTP 行为，全部离线。"""

import io
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import main
from modules.gold.backend.quotes import (GOLD_URL, GoldClient, GoldEndpoint, GoldError, GoldHourlyRunner,
                      PUBLIC_GOLD_URL, PublicGoldClient, GoldQuotesClient,
                      NoRedirect, format_gold_message, normalize_quote)
from server.web import create_handler
from modules.gold.backend.calendar import BEIJING, SGE_HOLIDAYS, domestic_session_start


NOW = datetime(2026, 12, 1, 9, 27, tzinfo=timezone.utc)
VENDOR = {"symbol": "XAU", "quote_currency": "USD", "unit": "troy_ounce", "contract_type": "spot",
          "price": "3653.39", "is_stale": False, "computed_at": "2026-12-01T09:27:00+00:00", "delayed_minutes": 15}


class Response(io.BytesIO):
    status = 200

    def geturl(self):
        return GOLD_URL


def quote():
    return normalize_quote(VENDOR, NOW)


def domestic_quote(at, **overrides):
    return {**quote(), "market": "domestic", "instrument": "AU9999-CNY-SPOT",
            "quote_currency": "CNY", "unit": "gram", "symbol": "Au99.99",
            "price": "780.00", "provider": "新浪财经公开行情", "delayed_minutes": None,
            "computed_at": at.isoformat(), "fetched_at": at.isoformat(), **overrides}


def beijing(value):
    return datetime.fromisoformat(value).replace(tzinfo=BEIJING)


class GoldCalendarTests(unittest.TestCase):
    def test_day_session_boundaries_and_midday_continuous_trading(self):
        for clock, expected in [("08:59:59", False), ("09:00:00", True), ("11:30:00", True),
                                ("12:00:00", True), ("13:29:59", True), ("15:29:59", True),
                                ("15:30:00", False), ("19:50:00", False), ("19:59:59", False),
                                ("20:00:00", True), ("23:59:59", True)]:
            at = beijing("2026-12-03T" + clock)
            with self.subTest(clock=clock):
                self.assertEqual(domestic_session_start(at) is not None, expected)
                self.assertEqual(domestic_session_start(at), domestic_session_start(at.astimezone(timezone.utc)))

    def test_friday_night_belongs_to_monday_and_saturday_tail_is_open(self):
        start = beijing("2026-12-04T20:00:00")
        self.assertEqual(domestic_session_start(start), start)
        self.assertEqual(domestic_session_start(beijing("2026-12-05T02:29:59")), start)
        for value in ["2026-12-05T02:30:00", "2026-12-05T10:00:00", "2026-12-05T20:00:00",
                      "2026-12-06T00:00:00", "2026-12-06T20:00:00", "2026-12-07T00:00:00"]:
            with self.subTest(value=value):
                self.assertIsNone(domestic_session_start(beijing(value)))
        self.assertIsNotNone(domestic_session_start(beijing("2026-12-07T09:00:00")))

    def test_official_2026_holidays_preceding_nights_and_reopening(self):
        for start, end in SGE_HOLIDAYS[2026]:
            day = start
            while day <= end:
                for hour in [0, 2, 10, 14, 20, 23]:
                    with self.subTest(day=day, hour=hour):
                        self.assertIsNone(domestic_session_start(datetime.combine(day, datetime.min.time(), BEIJING).replace(hour=hour)))
                day += timedelta(days=1)
        for value in ["2025-12-31T20:00:00", "2026-02-13T20:00:00", "2026-04-03T20:00:00",
                      "2026-04-30T20:00:00", "2026-06-18T20:00:00", "2026-09-24T20:00:00",
                      "2026-09-30T20:00:00", "2026-12-31T20:00:00", "2026-02-24T01:00:00",
                      "2026-02-14T10:00:00", "2026-10-10T10:00:00"]:
            with self.subTest(value=value):
                self.assertIsNone(domestic_session_start(beijing(value)))
        for value in ["2026-02-24T09:00:00", "2026-02-24T20:00:00", "2026-10-08T09:00:00"]:
            self.assertIsNotNone(domestic_session_start(beijing(value)))

    def test_naive_clock_is_rejected(self):
        with self.assertRaises(ValueError):
            domestic_session_start(datetime(2026, 12, 3, 12))


class GoldClientTests(unittest.TestCase):
    def test_actual_vendor_shape_decimal_units_delay_and_allowlisted_fields(self):
        result = normalize_quote({**VENDOR, "private_debug": "do-not-forward"}, NOW)
        self.assertEqual(result["price"], "3653.39")
        self.assertEqual(result["unit"], "troy_ounce")
        self.assertEqual(result["delayed_minutes"], 15)
        self.assertNotIn("private_debug", result)
        self.assertEqual(normalize_quote({k:v for k,v in VENDOR.items() if k != "delayed_minutes"}, NOW)["delayed_minutes"], None)

    def test_every_fetch_reads_upstream_with_bearer_at_fixed_origin(self):
        calls = []
        def opener(req, **kwargs):
            calls.append((req, kwargs))
            return Response(json.dumps(VENDOR).encode())
        client = GoldClient("test-gold-secret", opener=opener, clock=lambda: NOW)
        self.assertEqual(client.fetch()["price"], "3653.39")
        client.fetch()
        self.assertEqual(len(calls), 2)
        req, kwargs = calls[0]
        self.assertEqual(req.full_url, GOLD_URL)
        self.assertEqual(req.get_header("Authorization"), "Bearer test-gold-secret")
        self.assertEqual(kwargs["timeout"], 15)
        self.assertNotIn("test-gold-secret", repr(client))

    def test_invalid_or_missing_price_currency_units_dates_and_delay_are_rejected(self):
        for field, value in [("price", None), ("price", "NaN"), ("price", "Infinity"), ("price", "-1"),
                             ("price", 3653.39), ("price", "0"), ("price", "1e9"),
                             ("unit", "gram"), ("symbol", "XAG"), ("quote_currency", "CNY"),
                             ("contract_type", "futures"), ("computed_at", None), ("computed_at", "secret"),
                             ("computed_at", "2026-12-01T09:27:00"), ("computed_at", "2099-01-01T00:00:00Z"),
                             ("is_stale", "false"), ("delayed_minutes", -1), ("delayed_minutes", True)]:
            with self.subTest(field=field, value=value), self.assertRaises(GoldError):
                normalize_quote({**VENDOR, field:value}, NOW)

    def test_all_upstream_errors_are_safe_and_not_automatically_retried(self):
        for code, expected in [(401, "gold_auth"), (403, "gold_auth"), (429, "gold_quota"), (503, "gold_unavailable"), (302, "gold_unavailable")]:
            opener = Mock(side_effect=HTTPError(GOLD_URL, code, "test-gold-secret", {}, io.BytesIO(b"test-gold-secret")))
            with self.subTest(code=code), self.assertRaises(GoldError) as caught:
                GoldClient("test-gold-secret", opener=opener).fetch()
            self.assertEqual(caught.exception.code, expected)
            self.assertNotIn("test-gold-secret", str(caught.exception))
            self.assertEqual(opener.call_count, 1)
        for raw in (b"not json test-gold-secret", b"x"*65537):
            with self.assertRaises(GoldError):
                GoldClient("secret", opener=lambda *_a, **_k:Response(raw)).fetch()
        with self.assertRaises(GoldError) as caught:
            GoldClient("secret", opener=Mock(side_effect=TimeoutError("secret"))).fetch()
        self.assertNotIn("secret", str(caught.exception))

    def test_redirects_are_blocked(self):
        self.assertIsNone(NoRedirect().redirect_request(Request(GOLD_URL), None, 302, "found", {}, "https://other.example/"))
        response = Response(json.dumps(VENDOR).encode())
        response.geturl = lambda: "https://other.example/"
        with self.assertRaises(GoldError):
            GoldClient("secret", opener=lambda *_a, **_k:response).fetch()

    def test_rate_limit_does_not_return_old_quote_and_expires_after_minute(self):
        clock = [0]
        client = Mock()
        endpoint = GoldEndpoint(client, per_minute=2, monotonic=lambda:clock[0])
        endpoint.fetch(); endpoint.fetch()
        with self.assertRaises(GoldError) as caught:
            endpoint.fetch()
        self.assertEqual(caught.exception.status, 429)
        self.assertEqual(client.fetch.call_count, 2)
        clock[0] = 60
        endpoint.fetch()
        self.assertEqual(client.fetch.call_count, 3)


PUBLIC_ROWS = ('var hq_str_hf_XAU="3653.11,3626.590,3653.11,3653.46,3658.54,3587.44,17:27:00,3626.59,3628.57,0,0,0,2026-12-01,London Gold";\n'
               'var hq_str_gds_AU9999="780.00,0,779.10,780.00,786.00,768.20,15:30:00,784.93,782.50,532808,35.00,1123.00,2026-12-01,Au9999";')


class PublicGoldTests(unittest.TestCase):
    def client(self, body=PUBLIC_ROWS, clock=lambda:NOW):
        calls = []
        def opener(req, **kwargs):
            calls.append(req)
            result=Response(body.encode()); result.geturl=lambda:PUBLIC_GOLD_URL
            return result
        return PublicGoldClient(opener=opener,clock=clock),calls

    def test_two_spot_markets_correct_currency_unit_timestamp_no_bearer(self):
        client,calls=self.client()
        result=client.fetch()
        international,domestic=result["quotes"]
        self.assertEqual(international["quote_currency"],"USD")
        self.assertEqual(international["unit"],"troy_ounce")
        self.assertEqual(domestic["quote_currency"],"CNY")
        self.assertEqual(domestic["unit"],"gram")
        self.assertEqual(domestic["price"],"780.00")
        self.assertTrue(domestic["is_stale"])
        self.assertEqual(domestic["stale_reason"],"quote_age")
        self.assertIsNone(international["delayed_minutes"])
        self.assertFalse(international["is_stale"])
        self.assertIsNone(calls[0].get_header("Authorization"))
        self.assertEqual(calls[0].full_url,PUBLIC_GOLD_URL)
        self.assertEqual(result["errors"],[])
        client.fetch();self.assertEqual(len(calls),2)

    def test_invalid_domestic_quote_is_partial_without_relabeling_international(self):
        client,_=self.client(PUBLIC_ROWS.replace('gds_AU9999="780.00','gds_AU9999="0'))
        result=client.fetch()
        self.assertEqual(len(result["quotes"]),1)
        self.assertEqual(result["errors"][0]["market"],"domestic")
        self.assertEqual(result["quotes"][0]["market"],"international")

    def test_no_eval_invalid_body_future_date_and_upstream_error(self):
        for body in ['alert("secret")', PUBLIC_ROWS.replace("2026-12-01","2099-01-01"), "x"*65537]:
            client,_=self.client(body)
            with self.assertRaises(GoldError):client.fetch()
        with self.assertRaises(GoldError) as caught:
            PublicGoldClient(opener=Mock(side_effect=TimeoutError("private"))).fetch()
        self.assertNotIn("private",str(caught.exception))

    def test_api_is_optional_and_errors_do_not_hide_the_other_market(self):
        public,_=self.client()
        api=Mock();api.fetch.return_value=quote()
        combined=GoldQuotesClient(public,api)
        result=combined.fetch()
        self.assertEqual([q["provider"] for q in result["quotes"]],["goldprice.dev","新浪财经公开行情"])
        api.fetch.side_effect=GoldError("gold_quota","调用额度受限",503)
        result=combined.fetch()
        self.assertEqual([q["market"] for q in result["quotes"]],["domestic"])
        self.assertEqual(result["errors"][0]["market"],"international")
        api.fetch.side_effect=None
        failed=Mock();failed.fetch.side_effect=GoldError()
        result=GoldQuotesClient(failed,api).fetch()
        self.assertEqual([q["market"] for q in result["quotes"]],["international"])
        with self.assertRaises(GoldError):GoldQuotesClient(failed).fetch()

    def test_public_source_needs_no_api_key_and_push_contains_both_prices(self):
        with patch.dict(os.environ,{"GOLD_ENABLED":"true","GOLD_SOURCE":"sina"},clear=True):
            endpoint,runner=main.build_gold(scheduler_enabled=False)
            self.assertIsNone(endpoint.client.api_client);self.assertIsNone(runner)
        client,_=self.client()
        message=format_gold_message(client.fetch())
        for expected in ["美元 / 金衡盎司","人民币 / 克","Au99.99","可能休市或来源未更新","未承诺固定延迟"]:
            self.assertIn(expected,message)


class GoldHttpTests(unittest.TestCase):
    def setUp(self):
        from tests.fixtures import history_rows
        guard=patch("server.web.load_draws",return_value=history_rows(2));guard.start();self.addCleanup(guard.stop)
    def test_fresh_reads_head_no_fetch_safe_failure_and_independent_health(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = Mock(); client.fetch.side_effect = [quote(), {**quote(), "price":"3654.00"}, RuntimeError("test-gold-secret"), GoldError("gold_quota", "来源额度受限", 503)]
            handler = create_handler(data_path=Path("data/dlt.json"), runtime_dir=Path(tmp), web_root=Path("."), gold=client)
            with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
                root = f"http://127.0.0.1:{server.server_port}"
                try:
                    with urlopen(Request(root+"/api/gold", method="HEAD")) as r:self.assertEqual(r.read(), b"")
                    client.fetch.assert_not_called()
                    with urlopen(root+"/gold.html") as r:
                        self.assertIn("金价观察", r.read().decode("utf-8"))
                    client.fetch.assert_not_called()
                    for price in ["3653.39", "3654.00"]:
                        with urlopen(root+"/api/gold") as r:
                            self.assertEqual(r.headers["Cache-Control"], "no-store")
                            self.assertEqual(json.load(r)["price"], price)
                    for expected in [502,503]:
                        with self.assertRaises(HTTPError) as caught:urlopen(root+"/api/gold")
                        with caught.exception as r:
                            self.assertEqual(r.code, expected)
                            self.assertNotIn("test-gold-secret", r.read().decode())
                    with urlopen(root+"/api/health") as r:self.assertEqual(r.status, 200)
                    with urlopen(root+"/favicon.svg") as r:self.assertIn(b"<circle", r.read())
                    with urlopen(root+"/favicon.ico") as r:self.assertEqual(r.read(4), b"\x00\x00\x01\x00")
                    self.assertEqual(client.fetch.call_count, 4)
                finally:
                    server.shutdown();thread.join(3)
