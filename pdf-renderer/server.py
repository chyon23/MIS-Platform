"""HTML -> PDF with WeasyPrint. Internal service: listens on the Docker network / localhost only.

Security: the renderer never fetches anything. All CSS is inline and fonts are installed in the image,
so a branch or file name containing a URL cannot make the server call out (no SSRF).
"""
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from weasyprint import HTML
from weasyprint.urls import URLFetcher

MAX_HTML = 5 * 1024 * 1024


class NoFetch(URLFetcher):
    """Refuses every URL (http, file, data...). The missing resource is skipped, the PDF still renders."""

    def fetch(self, url, headers=None):
        raise ValueError(f"External resources are not allowed: {url[:80]}")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            self._reply(200, b"ok", "text/plain")
        else:
            self._reply(404, b"not found", "text/plain")

    def do_POST(self):
        if self.path != "/pdf":
            return self._reply(404, b"not found", "text/plain")
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_HTML:
            return self._reply(413, b"html too large or empty", "text/plain")
        html = self.rfile.read(length).decode("utf-8")
        try:
            pdf = HTML(string=html, url_fetcher=NoFetch()).write_pdf()
        except Exception as e:  # report the error to the API instead of dropping the connection
            return self._reply(500, str(e)[:500].encode(), "text/plain")
        self._reply(200, pdf, "application/pdf")

    def _reply(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # one short line per request, no request bodies
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "5005"))), Handler).serve_forever()
