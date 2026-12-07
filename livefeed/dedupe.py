"""Live-feed dedupe: same job = same requisition id (ats:board:native id) OR same canonical apply URL.
Title+city alone never merges: two requisitions can share both."""
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

TRACKING = {"gclid", "fbclid", "ref", "refid", "gh_src", "gh_jid_src", "source", "src", "lever-source", "lever-origin",
            "mc_cid", "mc_eid", "trk", "campaign"}


def canonical_url(url):
    """Lowercase scheme+host, drop fragment, default port, tracking params (utm_*, gclid, ref, lever-source...), trailing '/'."""
    u = urlsplit(url.strip())
    q = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True)
         if not k.lower().startswith("utm_") and k.lower() not in TRACKING]
    host = (u.hostname or "").lower()
    return urlunsplit((u.scheme.lower(), host, u.path.rstrip("/") or "/", urlencode(sorted(q)), ""))


def dedupe_live(jobs):
    """Keep first occurrence (callers sort newest first). -> (kept, n_merged)."""
    ids, urls, out = set(), set(), []
    for j in jobs:
        u = canonical_url(j["apply_url"])
        if j["id"] in ids or u in urls:
            continue
        ids.add(j["id"]); urls.add(u); out.append(j)
    return out, len(jobs) - len(out)
