"""GET /jobs?city=Pune&q=analyst[&fresher_only=false] -> JSON, newest first. GET /version, GET /health. Run: python -m jobfeed.server"""
import json, os
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from jobfeed.feed import load, search

JOBS = load(os.path.join(os.path.dirname(__file__), "..", "data", "jobs.json"))

STARTED_AT = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def version_info():
    """Deployed revision (Render sets RENDER_GIT_COMMIT) so a deploy can be matched to a tested commit."""
    return {"status": "ok", "commit": os.environ.get("RENDER_GIT_COMMIT") or "unknown", "started_at": STARTED_AT,
            "dataset": "fictional-demo", "jobs": len(JOBS)}

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/version":
            return self._send(200, version_info())
        if u.path == "/health":
            return self._send(200, {"status": "ok"})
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
