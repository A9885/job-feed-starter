"""HTTP layer. URLs are built only from three allow-listed https hosts; ids are validated."""
import json, re, time, urllib.error, urllib.request
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

UA = "fresher-job-feed/1.0 (+https://github.com/A9885/job-feed-starter)"
URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
}
ID_RE = re.compile(r"[A-Za-z0-9_-]+")
MAX_BYTES = 30_000_000
MAX_RETRY_WAIT = 30      # seconds: longest single Retry-After we will sit through
FETCH_BUDGET = 90        # seconds of sleeping allowed per board (all retries together)
RUN_BUDGET = 480         # seconds for the whole refresh; boards not started by then keep their previous jobs


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # redirects would escape the host allow-list
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def build_url(ats, board_id):
    if ats not in URLS or not isinstance(board_id, str) or not ID_RE.fullmatch(board_id):
        raise ValueError(f"rejected source ats={ats!r} id={board_id!r}")
    return URLS[ats].format(board_id)


def retry_after(value, now=None):
    """Retry-After header (delta-seconds or HTTP-date) -> seconds >= 0, or None if absent/garbage."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return int(value)
    try:
        d = parsedate_to_datetime(value)
        return max(0, int((d - (now or datetime.now(timezone.utc))).total_seconds()))
    except (TypeError, ValueError):
        return None


def fetch_json(ats, board_id, timeout=20, retries=2, sleep=time.sleep):
    """GET + parse JSON. Retries network errors, 5xx and 429. Honors Retry-After (429/503) within MAX_RETRY_WAIT per wait
    and FETCH_BUDGET total: a longer demand fails fast (board keeps its previous jobs) instead of stalling the run."""
    slept = 0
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
            ra = retry_after(e.headers.get("Retry-After")) if e.code in (429, 503) and e.headers else None
            if ra is not None:
                if ra > MAX_RETRY_WAIT or slept + ra > FETCH_BUDGET:
                    raise RuntimeError(f"HTTP {e.code}, Retry-After {ra}s exceeds budget") from e
                slept += ra
                sleep(ra)
                continue
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt == retries:
                raise RuntimeError(f"network error: {e}") from e
        sleep(2 ** attempt)
        slept += 2 ** attempt


def fetch_all(companies, fetch=fetch_json, workers=4, budget=RUN_BUDGET):
    """-> list of (data, error) aligned with companies. Never raises."""
    end = time.monotonic() + budget

    def one(c):
        if time.monotonic() > end:
            return None, "time budget exhausted before this board started"
        try:
            return fetch(c["ats"], c["id"]), None
        except Exception as e:  # any failure is per-company
            return None, f"{type(e).__name__}: {e}"[:200]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(one, companies))
