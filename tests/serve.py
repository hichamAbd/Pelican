"""Serves the setup page on this PC for tests; POST /_out/<name> saves a result in tests/out."""
import http.server, pathlib, re
ROOT = pathlib.Path(__file__).resolve().parent.parent
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a): super().__init__(*a, directory=str(ROOT))
    def do_POST(self):
        name = self.path.removeprefix("/_out/")
        if not re.fullmatch(r"[a-z0-9.-]{1,40}", name): return self.send_error(400)
        (ROOT / "tests/out" / name).write_bytes(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(204); self.end_headers()
    def end_headers(self): self.send_header("Cache-Control", "no-store"); super().end_headers()
    def log_message(self, *a): pass
H.extensions_map = {**H.extensions_map, ".js": "text/javascript"}
http.server.ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
