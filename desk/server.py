"""Thin loopback transport for one local operator."""
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
from threading import Thread

from .app import Busy

PUBLIC = Path(__file__).with_name("web")
STATIC = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
          "/mark.svg": ("mark.svg", "image/svg+xml")}
for module in ("api", "main", "views", "icons", "forms"):
    STATIC["/" + module + ".js"] = (module + ".js", "text/javascript")
MAX_BODY = 24 * 1024**2


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, desk, port=0):
        self.desk = desk
        self.token = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host
        self.url = self.origin + "/#" + self.token


class Handler(BaseHTTPRequestHandler):
    server_version = "BusinessDesk"
    sys_version = ""
    timeout = 15

    def log_message(self, *args):
        pass  # Requests may contain document metadata. Keep no access log.

    def _send(self, status, data, mime="application/json"):
        if mime == "application/json":
            data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; script-src 'self'; "
                         "connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionError, TimeoutError):
            pass

    def _local(self):
        return (self.headers.get_all("Host") == [self.server.host] and
                self.headers.get("Sec-Fetch-Site", "none") in ("same-origin", "none") and
                self.headers.get("Origin", self.server.origin) == self.server.origin)

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "この端末から開いてください。"})
        asset = STATIC.get(self.path)
        if not asset:
            return self._send(404, {"error": "見つかりません。"})
        return self._send(200, (PUBLIC / asset[0]).read_bytes(), asset[1])

    def do_POST(self):
        if (not self._local() or not secrets.compare_digest(
                self.headers.get("X-Desk-Token", "").encode(), self.server.token.encode())):
            return self._send(403, {"error": "接続が切れました。起動時に表示されたURLから開き直してください。"})
        if not self.path.startswith("/api/"):
            return self._send(404, {"error": "未対応の操作です。"})
        if self.headers.get_content_type() != "application/json" or "Transfer-Encoding" in self.headers:
            return self._send(415, {"error": "JSONで送信してください。"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                return self._send(413, {"error": "送信できるサイズを超えました。資料を分けてください。"})
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            op = self.path[5:]
            if op == "exit" and body == {"confirm": True}:
                self.server.desk.close()
                self._send(200, {"ok": True})
                Thread(target=self.server.shutdown, daemon=True).start()
                return
            self._send(HTTPStatus.OK, self.server.desk.call(op, body))
        except Busy as exc:
            self._send(409, {"error": str(exc)})
        except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError,
                TypeError, KeyError, AttributeError):
            self._send(400, {"error": "入力内容と資料の形式を確認してください。"})
        except ValueError as exc:
            self._send(400, {"error": str(exc)[:480]})
        except OSError:
            self._send(409, {"error": "作業先のファイルを開けません。使用中のファイルと権限を確認してください。"})
        except Exception:
            self._send(500, {"error": "処理を完了できませんでした。最新の状態を確認してください。"})
