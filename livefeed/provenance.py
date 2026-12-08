"""Apply-URL provenance: hostname allow-listing is not enough on shared ATS domains (jobs.lever.co/<anyone>/<anything>),
so the URL must also name THIS board and THIS requisition. Mirrored in docs/index.html (provenance())."""
from urllib.parse import parse_qs, urlsplit

GH_BOARD_HOSTS = ("boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io")


def apply_url_ok(ats, board, native_id, url):
    try:
        u = urlsplit(url)
        host, path = u.hostname, u.path
        native_id = str(native_id)
        if ats == "lever":
            return host == "jobs.lever.co" and path.rstrip("/") == f"/{board}/{native_id}"
        if ats == "ashby":
            return host == "jobs.ashbyhq.com" and path.rstrip("/") == f"/{board}/{native_id}"
        if ats == "greenhouse":
            if host in GH_BOARD_HOSTS:
                return path.rstrip("/") == f"/{board}/jobs/{native_id}"
            ids = parse_qs(u.query).get("gh_jid", [])  # employer career site: Greenhouse embeds the requisition id
            return bool(ids) and all(i == native_id for i in ids)
    except ValueError:
        pass
    return False


def id_parts(job_id):
    """'lever:paytm:uuid' -> ('lever', 'paytm', 'uuid'); None if malformed."""
    p = job_id.split(":", 2) if isinstance(job_id, str) else []
    return tuple(p) if len(p) == 3 and all(p) else None
