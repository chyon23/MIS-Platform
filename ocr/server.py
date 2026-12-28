"""Layout OCR service: reads photos of forms whose layout was saved once. Internal: only the API calls it.

Photos are processed in memory and never stored or sent anywhere; no AI, no network.
POST /read  JSON {"photo": base64, "templates": [{"id", "sample": base64, "spec": {...}, "kinds": {field: type}}]}
         -> {"template": id or null, "inliers": n, "rows": [...], "unclear": [{"row", "field"}]}
"""
import base64
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from reader import read

MAX_BODY = 60 * 1024 * 1024  # one 5 MB photo plus a few samples, base64
busy = threading.Semaphore(max(1, (os.cpu_count() or 2) // 2))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._reply(200, {"ok": True}) if self.path == "/health" else self._reply(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/read":
            return self._reply(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            return self._reply(413, {"error": "body too large or empty"})
        try:
            body = json.loads(self.rfile.read(length))
            templates = [{**t, "sample": base64.b64decode(t["sample"])} for t in body["templates"]]
            with busy:
                result = read(base64.b64decode(body["photo"]), templates)
        except (ValueError, KeyError, TypeError) as e:
            return self._reply(422, {"error": f"could not read the photo: {str(e)[:200]}"})
        self._reply(200, result)

    def _reply(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):  # one short line per request, never the photo or what was read
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 5007), Handler).serve_forever()
