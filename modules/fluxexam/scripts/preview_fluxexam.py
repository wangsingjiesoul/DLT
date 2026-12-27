"""Loopback-only static and API preview, without starting DLT jobs or loading .env."""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from server.site import resolve_static_path, security_headers


class PreviewServer(ThreadingHTTPServer):
    # A reload can request all styles and deferred scripts before the last tab closes.
    request_queue_size = 64


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path.startswith("/flux-word/api/"):
            return self.api()
        file = resolve_static_path(Path(__file__).resolve().parents[3], path)
        if file is None:
            return self.send_error(404)
        types = {".html": "text/html", ".png": "image/png", ".svg": "image/svg+xml", ".js": "text/javascript", ".css": "text/css"}
        self.respond(200, types.get(file.suffix, "application/octet-stream"), file.read_bytes())

    def api(self):
        if self.headers.get("Host") != "127.0.0.1:8037":
            return self.send_error(403)
        path = self.path.removeprefix("/flux-word")
        summary = self.command == "GET" and urlsplit(path).path in {
            "/api/learning/summary", "/api/account/preferences",
        }
        if not (summary or path.startswith("/api/exam/") or path in ("/api/auth/login", "/api/auth/register", "/api/auth/code", "/api/auth/verify", "/api/auth/reset", "/api/auth/close")):
            return self.send_error(404)
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 <= size <= 131072:
            return self.send_error(413)
        upstream = HTTPConnection("127.0.0.1", 18087, timeout=10)
        try:
            headers = {k: self.headers[k] for k in ("Authorization", "Content-Type") if k in self.headers}
            upstream.request(self.command, path, self.rfile.read(size), headers)
            res = upstream.getresponse()
            body = res.read()
        except OSError:
            self.send_error(502)
        else:
            self.respond(res.status, res.getheader("Content-Type", "application/json"), body)
        finally:
            upstream.close()

    do_POST = do_PUT = api

    def respond(self, status, mime, body):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        for k, v in security_headers():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    PreviewServer(("127.0.0.1", 8037), Handler).serve_forever()
