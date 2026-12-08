"""Apply-URL verification, one function used by the refresh, the snapshot validator and (mirrored) the frontend.
https only, no credentials, default port only (none or 443), and the host must be allowed FOR THIS board:
  lever/ashby: the ATS host, path /<board>/<requisition> (board slug case-insensitive)
  greenhouse : an ATS host with path exactly /<board>/jobs/<requisition>, OR the employer career host bound to this
               board (hosts.EMPLOYER_HOSTS) carrying every gh_jid=<requisition>."""
import re
from urllib.parse import parse_qs, urlsplit
from livefeed.hosts import ATS_HOSTS, EMPLOYER_HOSTS


def _path_is(path, board, native_id, mid=""):
    """/<board>[/jobs]/<requisition>: the board slug is case-insensitive (Ashby serves '/Tekion/' for board 'tekion'), the requisition exact."""
    pre = f"/{board}/{mid}"
    return path[:len(pre)].lower() == pre.lower() and path[len(pre):] == native_id


def apply_url_ok(ats, board, native_id, url):
    # Same raw-string guards as the frontend: backslashes, dot segments and %-escapes in the path are never legitimate
    # here and would let Python and a browser's URL parser disagree about which path they are looking at.
    if not isinstance(url, str) or "\\" in url or re.search(r"/\.{1,2}(?:[/?#]|$)", url) or "%" in re.split(r"[?#]", url)[0]:
        return False
    try:
        u = urlsplit(url)
        host, path, native_id = u.hostname, u.path, str(native_id)
        if u.scheme != "https" or u.username or u.password or u.port not in (None, 443) or not host:
            return False
        if ats == "smartrecruiters":  # /<Company>/<postingId>[-title-slug]
            pre = f"/{board}/{native_id}".lower()
            return host in ATS_HOSTS[ats] and re.fullmatch(re.escape(pre) + r"(?:-[a-z0-9_-]*)?", path.lower()) is not None
        if ats in ("lever", "ashby"):
            return host in ATS_HOSTS[ats] and _path_is(path, board, native_id)
        if ats == "greenhouse":
            if host in ATS_HOSTS["greenhouse"]:
                return _path_is(path, board, native_id, "jobs/")
            ids = parse_qs(u.query, keep_blank_values=True).get("gh_jid", [])  # blanks kept: "?gh_jid=42&gh_jid=" is ambiguous
            return host in EMPLOYER_HOSTS.get(board, ()) and bool(ids) and all(i == native_id for i in ids)
    except ValueError:
        pass
    return False


def id_parts(job_id):
    """'lever:paytm:uuid' -> ('lever', 'paytm', 'uuid'); None if malformed."""
    p = job_id.split(":", 2) if isinstance(job_id, str) else []
    return tuple(p) if len(p) == 3 and all(p) else None
