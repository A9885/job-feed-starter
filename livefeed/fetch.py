"""HTTP layer. URLs are built only from three allow-listed https hosts; ids are validated."""
import json, re, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "fresher-job-feed/1.0 (+https://github.com/A9885/job-feed-starter)"
URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
}
ID_RE = re.compile(r"[A-Za-z0-9_-]+")
MAX_BYTES = 30_000_000


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # redirects would escape the host allow-list
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def build_url(ats, board_id):
    if ats not in URLS or not isinstance(board_id, str) or not ID_RE.fullmatch(board_id):
        raise ValueError(f"rejected source ats={ats!r} id={board_id!r}")
    return URLS[ats].format(board_id)


def fetch_json(ats, board_id, timeout=20, retries=2, sleep=time.sleep):
    """GET + parse JSON. Retries network errors, 5xx and 429 with backoff. Raises on failure."""
    req = urllib.request.Request(build_url(ats, board_id), headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(retries + 1):
        try:
            with _opener.open(req, timeout=timeout) as r:
                body = r.read(MAX_BYTES + 1)
                if len(body) > MAX_BYTES:
                    raise RuntimeError("response too large")
                return json.loads(body.decode("utf-8"))
        except urllib.error.HTTPError as e:
            if not (e.code >= 500 or e.code == 429) or attempt == retries:
                raise RuntimeError(f"HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt == retries:
                raise RuntimeError(f"network error: {e}") from e
        sleep(2 ** attempt)


def fetch_all(companies, fetch=fetch_json, workers=4):
    """-> list of (data, error) aligned with companies. Never raises."""
    def one(c):
        try:
            return fetch(c["ats"], c["id"]), None
        except Exception as e:  # any failure is per-company
            return None, f"{type(e).__name__}: {e}"[:200]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(one, companies))
