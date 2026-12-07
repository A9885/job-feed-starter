"""GET /jobs?city=Pune&q=analyst[&fresher_only=false] -> JSON, newest first. Run: python -m jobfeed.server"""
import json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from jobfeed.feed import load, search

JOBS = load(os.path.join(os.path.dirname(__file__), "..", "data", "jobs.json"))

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        if u.path != "/jobs":
            return self._send(404, {"error": "not found"})
        q = parse_qs(u.query)
        one = lambda k: q.get(k, [None])[0]
        fresher = (one("fresher_only") or "true").lower() != "false"
        self._send(200, search(JOBS, one("city"), one("q"), fresher))

    def _send(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

if __name__ == "__main__":
    ThreadingHTTPServer(("", int(os.environ.get("PORT", 8000))), H).serve_forever()
