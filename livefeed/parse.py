"""Per-ATS parsers -> common dicts (India jobs only). Raise ValueError on unexpected shape."""
import html, re
from datetime import datetime, timezone
from jobfeed.feed import normalize_city

CITIES = ("bengaluru|bangalore|mumbai|pune|hyderabad|gurugram|gurgaon|new delhi|delhi|noida|chennai|"
          "kolkata|ahmedabad|kochi|jaipur|chandigarh|thiruvananthapuram|coimbatore|indore|mysuru|mysore|"
          "bhubaneswar|lucknow|nagpur|vadodara|navi mumbai|gandhinagar|visakhapatnam")
INDIA_RE = re.compile(rf"\b(india|{CITIES})\b", re.I)
CITY_RE = re.compile(rf"\b({CITIES})\b", re.I)
MAXLEN = 200


def html_to_text(s):
    s = html.unescape(s or "")  # Greenhouse content is HTML-escaped
    s = re.sub(r"<[^>]*>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def is_india(text):
    return bool(text and INDIA_RE.search(text))


def city_of(text):
    m = CITY_RE.search(text or "")
    if m:
        return normalize_city(m.group(1))
    return "Remote (India)" if "remote" in (text or "").lower() else "India"


def iso(v):
    """ISO string or epoch-ms -> UTC 'Z' string, else None."""
    try:
        if isinstance(v, (int, float)):
            d = datetime.fromtimestamp(v / 1000, timezone.utc)
        else:
            d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def _job(native_id, title, location, url, posted, desc):
    if not (native_id and isinstance(title, str) and title.strip() and isinstance(url, str) and url.startswith("https://")):
        return None
    location = str(location)[:MAXLEN]
    return {"native_id": str(native_id), "title": re.sub(r"\s+", " ", title).strip()[:MAXLEN], "location": location,
            "city": city_of(location), "apply_url": url, "posted_at": iso(posted), "desc": desc}


def _list(data, key):
    items = data.get(key) if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError("unexpected shape: no job list")
    return [j for j in items if isinstance(j, dict)]


def parse_greenhouse(data):
    out, name = [], None
    for j in _list(data, "jobs"):
        name = name or (j.get("company_name") or "").strip() or None
        loc = (j.get("location") or {}).get("name") or ""
        if is_india(loc):
            r = _job(j.get("id"), j.get("title"), loc, j.get("absolute_url"),
                     j.get("first_published") or j.get("updated_at"), html_to_text(j.get("content")))
            if r:
                out.append(r)
    return out, name


def parse_lever(data):
    out = []
    for j in _list(data, None):
        cat = j.get("categories") or {}
        loc = cat.get("location") or ""
        country = j.get("country")
        if not (country == "IN" if country else is_india(loc)):
            continue
        if not is_india(loc):  # country says IN but text has no city/India
            loc = f"{loc}, India".strip(", ")
        desc = " ".join([j.get("descriptionPlain") or ""] + [html_to_text(x.get("text", "") + " " + x.get("content", ""))
                        for x in j.get("lists") or [] if isinstance(x, dict)] + [j.get("additionalPlain") or ""])
        r = _job(j.get("id"), j.get("text"), loc, j.get("hostedUrl") or j.get("applyUrl"), j.get("createdAt"), desc)
        if r:
            out.append(r)
    return out, None


def parse_ashby(data):
    out = []
    for j in _list(data, "jobs"):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [s.get("location", "") if isinstance(s, dict) else str(s)
                                            for s in j.get("secondaryLocations") or []]
        country = ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry") or ""
        loc = next((x for x in locs if is_india(x)), None)
        if loc is None and country.strip().lower() == "india":
            loc = f"{locs[0]}, India".strip(", ")
        if loc is None:
            continue
        r = _job(j.get("id"), j.get("title"), loc, j.get("jobUrl") or j.get("applyUrl"),
                 j.get("publishedAt"), j.get("descriptionPlain") or "")
        if r:
            out.append(r)
    return out, None


PARSERS = {"greenhouse": parse_greenhouse, "lever": parse_lever, "ashby": parse_ashby}
