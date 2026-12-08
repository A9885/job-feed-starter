"""HTTP layer. URLs are built only from three allow-listed https hosts; ids are validated."""
import functools, json, re, time, urllib.error, urllib.request
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

UA = "fresher-job-feed/1.0 (+https://github.com/A9885/job-feed-starter)"
URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
    "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{}/postings?country=in&limit=100",
}
SR_DETAIL = "https://api.smartrecruiters.com/v1/companies/{}/postings/{}"
SR_MAX_PAGES = 20      # 2,000 India postings per company per run
SR_MAX_DETAILS = 150   # description fetches per company per run (the list has no description; the classifier needs one)
SR_PROMISING = re.compile(r"\b(intern(?:ship)?s?|trainee|graduate|fresher|apprentice\w*|entry|junior|campus|associate)\b", re.I)
ID_RE = re.compile(r"[A-Za-z0-9_-]+")
MAX_BYTES = 30_000_000
MAX_RETRY_WAIT = 30      # seconds: longest single Retry-After we will sit through
FETCH_BUDGET = 90        # seconds of sleeping allowed per board (all retries together)
RUN_BUDGET = 480         # seconds: the refresh's soft deadline (see fetch_json). Worst case = RUN_BUDGET + one in-flight socket
                         # operation (<= 20 s) + parsing; the workflow step timeout (9 min) is the hard stop above that.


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


def fetch_json(ats, board_id, timeout=20, retries=2, sleep=time.sleep, deadline=None, clock=time.monotonic, url=None):
    """GET + parse JSON. Retries network errors, 5xx and 429. Honors Retry-After (429/503) within MAX_RETRY_WAIT per wait
    and FETCH_BUDGET total: a longer demand fails fast (board keeps its previous jobs) instead of stalling the run.
    `deadline` (monotonic seconds) is the run's end: no attempt starts after it, each socket timeout is capped by the time
    left, the body is read in chunks with the deadline checked between chunks, and a retry wait that would cross it is
    refused. NOT a hard kill: one socket operation already in flight may overrun by up to `timeout` seconds."""
    if ats == "smartrecruiters" and url is None:
        return _fetch_sr(board_id, timeout=timeout, retries=retries, sleep=sleep, deadline=deadline, clock=clock)
    req = urllib.request.Request(url or build_url(ats, board_id), headers={"User-Agent": UA, "Accept": "application/json"})
    slept = 0

    def left():
        return None if deadline is None else deadline - clock()

    def wait(sec):
        nonlocal slept
        rem = left()
        if rem is not None and sec >= rem:
            raise RuntimeError("retry wait would exceed the run time budget")
        slept += sec
        sleep(sec)

    for attempt in range(retries + 1):
        rem = left()
        if rem is not None and rem <= 0:
            raise RuntimeError("run time budget exhausted")
        try:
            with _opener.open(req, timeout=timeout if rem is None else min(timeout, rem)) as r:
                body = b""
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise RuntimeError("response too large")
                    if deadline is not None and clock() > deadline:
                        raise RuntimeError("run time budget exhausted while reading the response")
                return json.loads(body.decode("utf-8"))
        except urllib.error.HTTPError as e:
            if not (e.code >= 500 or e.code == 429) or attempt == retries:
                raise RuntimeError(f"HTTP {e.code}") from e
            ra = retry_after(e.headers.get("Retry-After")) if e.code in (429, 503) and e.headers else None
            if ra is not None:
                if ra > MAX_RETRY_WAIT or slept + ra > FETCH_BUDGET:
                    raise RuntimeError(f"HTTP {e.code}, Retry-After {ra}s exceeds budget") from e
                wait(ra)
                continue
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt == retries:
                raise RuntimeError(f"network error: {e}") from e
        wait(2 ** attempt)


def _fetch_sr(board_id, **kw):
    """SmartRecruiters public Posting API (no key): India postings listed page by page, then ONE detail request per promising posting
    (entry/internship/associate level or a fresher-like title) for the description and the official posting URL.
    Anything beyond SR_MAX_DETAILS is counted in `truncated` (the parser marks the response incomplete: never read as closed)."""
    build_url("smartrecruiters", board_id)  # validates the id
    base = build_url("smartrecruiters", board_id)
    content, total = [], None
    for page in range(SR_MAX_PAGES):
        d = fetch_json("smartrecruiters", board_id, url=f"{base}&offset={page * 100}", **kw)
        got = d.get("content") if isinstance(d, dict) else None
        if not isinstance(got, list):
            raise RuntimeError("unexpected SmartRecruiters response")
        content += got
        total = d.get("totalFound")
        if not got or len(content) >= (total or 0):
            break
    else:
        total = max(total or 0, len(content) + 1)  # page cap hit: more exist than we read
    def promising(p):
        lvl = ((p.get("experienceLevel") or {}).get("id") or "")
        return lvl in ("entry_level", "internship", "associate") or bool(SR_PROMISING.search(p.get("name") or ""))
    todo = [p for p in content if isinstance(p, dict) and promising(p) and str(p.get("id", "")).isdigit()]
    for p in todo[:SR_MAX_DETAILS]:
        p["_detail"] = fetch_json("smartrecruiters", board_id, url=SR_DETAIL.format(board_id, p["id"]), **kw)
    return {"content": content, "totalFound": total, "truncated": max(0, len(todo) - SR_MAX_DETAILS) + (1 if total and len(content) < total else 0)}


def fetch_all(companies, fetch=fetch_json, workers=4, budget=RUN_BUDGET):
    """-> list of (data, error) aligned with companies. Never raises."""
    end = time.monotonic() + budget
    if fetch is fetch_json:  # injected test fetchers keep their 2-argument form
        fetch = functools.partial(fetch_json, deadline=end)

    def one(c):
        if time.monotonic() > end:
            return None, "time budget exhausted before this board started"
        try:
            return fetch(c["ats"], c["id"]), None
        except Exception as e:  # any failure is per-company
            return None, f"{type(e).__name__}: {e}"[:200]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(one, companies))
