"""统一站点的 HTTP 集成检查，不读取真实 .env、不调用 AI 或推送。"""

from contextlib import closing, contextmanager
from html.parser import HTMLParser
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock
from urllib.parse import urljoin, urlsplit

from server.web import create_handler


class PageReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.resources = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and attrs.get("src"):
            self.resources.append(attrs["src"])
        if tag == "link" and attrs.get("rel") in {"stylesheet", "icon", "alternate icon"}:
            self.resources.append(attrs["href"])
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])


@contextmanager
def site():
    with tempfile.TemporaryDirectory() as tmp:
        gold = Mock()
        predict = Mock(side_effect=AssertionError("静态页面不能调用 AI"))
        handler = create_handler(data_path=Path(tmp) / "missing-data.json", runtime_dir=Path(tmp),
                                 web_root=Path("."), gold=gold, predict_func=predict)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield server.server_port, gold, predict
            finally:
                server.shutdown()
                thread.join(3)


def request(port, path, method="GET"):
    with closing(HTTPConnection("127.0.0.1", port, timeout=3)) as connection:
        connection.request(method, path)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()


class SiteTests(unittest.TestCase):
    def test_three_pages_and_their_actual_resources_load_without_data_or_upstream(self):
        with site() as (port, gold, predict):
            pages = {}
            for path, title in (("/", "欢迎来到"), ("/dlt/", "本期十注候选"), ("/gold/", "金价观察"),
                                ("/flux-exam/", "知岸")):
                status, headers, body = request(port, path)
                self.assertEqual(status, 200, path)
                self.assertIn("text/html", headers["Content-Type"])
                self.assertIn(title, body.decode("utf-8"))
                self.assertIn("Content-Security-Policy", headers)
                parsed = PageReferences()
                parsed.feed(body.decode("utf-8"))
                pages[path] = parsed
                for reference in parsed.resources:
                    resource = urlsplit(urljoin(path, reference)).path
                    status, resource_headers, resource_body = request(port, resource)
                    self.assertEqual(status, 200, resource)
                    self.assertTrue(resource_body, resource)
                    self.assertEqual(resource_headers["Cache-Control"], "no-store")
                    status, head_headers, head_body = request(port, resource, "HEAD")
                    self.assertEqual(status, 200)
                    self.assertEqual(int(head_headers["Content-Length"]), len(resource_body))
                    self.assertEqual(head_body, b"")
                self.assertEqual(request(port, path, "HEAD")[2], b"")
            self.assertIn("/dlt/", pages["/"].links)
            self.assertIn("/gold/", pages["/"].links)
            self.assertIn("/flux-word/", pages["/"].links)
            self.assertIn("/flux-exam/", pages["/"].links)
            self.assertEqual(request(port, "/flux-exam/icons.svg")[0], 200)
            self.assertIn("/gold/", pages["/dlt/"].links)
            self.assertIn("/dlt/", pages["/gold/"].links)
            for path in ("/dlt/", "/gold/"):
                self.assertIn("/", pages[path].links)
            home_script = request(port, "/home/app.js")[2]
            dlt_script = request(port, "/dlt/app.js")[2]
            self.assertNotEqual(home_script, dlt_script)
            self.assertEqual(dlt_script, Path("modules/dlt/web/app.js").read_bytes())
            self.assertEqual(home_script, Path("modules/home/web/app.js").read_bytes())
            gold.fetch.assert_not_called()
            predict.assert_not_called()

    def test_directory_and_old_gold_redirects_have_fixed_targets_for_get_and_head(self):
        with site() as (port, gold, predict):
            for path, target in (("/dlt", "/dlt/"), ("/gold", "/gold/"), ("/flux-word", "/flux-word/"),
                                 ("/flux-exam", "/flux-exam/"), ("/gold.html", "/gold/"), ("/dlt/gold.html", "/gold/")):
                for method in ("GET", "HEAD"):
                    status, headers, body = request(port, path + "?next=https://invalid.example/", method)
                    self.assertEqual(status, 308)
                    self.assertEqual(headers["Location"], target)
                    self.assertEqual(body, b"")
            gold.fetch.assert_not_called()
            predict.assert_not_called()

    def test_unknown_routes_and_traversal_do_not_expose_files(self):
        with site() as (port, gold, predict):
            for path in ("/missing", "/gold/app.js", "/dlt/home/app.js", "/dlt/.env",
                         "/../main.py", "/%2e%2e/.env", "/gold/%2e%2e/index.html",
                         "/home/..%5cindex.html", "/api/admin/status",
                         "/modules/dlt/backend/ai.py", "/server/learning/pom.xml",
                         "/flux-exam/../backend/src/", "/flux-word/assets/../../source-manifest.json"):
                self.assertEqual(request(port, path)[0], 404, path)
            gold.fetch.assert_not_called()
            predict.assert_not_called()

    def test_fluxword_packaged_page_assets_and_security_are_isolated(self):
        with site() as (port, gold, predict):
            status, headers, body = request(port, '/flux-word/')
            self.assertEqual(status, 200)
            self.assertIn('FluxWord', body.decode())
            self.assertIn("style-src 'self' 'unsafe-inline'", headers['Content-Security-Policy'])
            parser = PageReferences()
            parser.feed(body.decode())
            for reference in parser.resources:
                path = urlsplit(urljoin('/flux-word/', reference)).path
                self.assertEqual(request(port, path)[0], 200, path)
            for path in ('/flux-word/api/account', '/flux-word/.env', '/flux-word/../main.py', '/flux-word/%2e%2e/index.html'):
                self.assertEqual(request(port, path)[0], 404)
            self.assertNotIn("'unsafe-inline'", request(port, '/')[1]['Content-Security-Policy'])
            gold.fetch.assert_not_called()
            predict.assert_not_called()


if __name__ == "__main__":
    unittest.main()
