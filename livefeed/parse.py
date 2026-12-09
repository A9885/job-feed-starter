"""Per-ATS parsers -> common dicts (India jobs only). Raise ValueError on unexpected shape.

Response schemas (checked before a fetch counts as successful):
  greenhouse: dict with list `jobs`;  lever: bare list;  ashby: dict with list `jobs`.
  Each entry needs an id, a title and an apply URL; malformed entries are counted (`Result.bad`), and if more
  than half of a non-empty list is malformed the whole response is rejected (ValueError -> board treated as failed).
  A correct-shape empty list is a genuinely empty board (Result.listed == 0).
Country: explicit metadata (Lever `country`, Ashby address country) beats city-name matching; an explicit
  non-India country word in the text ("Hyderabad, Pakistan") beats a city token. A vacancy may list several
  cities (`cities`, primary first); only India-accepted location segments contribute cities.
"""
import html, re
from datetime import datetime, timezone
from urllib.parse import urlsplit
from jobfeed.feed import normalize_city
from livefeed.classify import CLOSED
from livefeed import location as _loc
from livefeed.hosts import TRUSTED_HOSTS

CITIES = ("bengaluru|bangalore|mumbai|pune|hyderabad|gurugram|gurgaon|new delhi|delhi|noida|chennai|"
          "kolkata|ahmedabad|kochi|jaipur|chandigarh|thiruvananthapuram|coimbatore|indore|mysuru|mysore|"
          "bhubaneswar|lucknow|nagpur|vadodara|navi mumbai|gandhinagar|visakhapatnam|surat|thane|nashik|aurangabad|"
          "rajkot|bhopal|patna|ranchi|raipur|guwahati|dehradun|mangaluru|mangalore|madurai|tiruchirappalli|trichy|"
          "kozhikode|mohali|panchkula|faridabad|ghaziabad|greater noida|kanpur|agra|varanasi|amritsar|ludhiana|jodhpur|"
          "udaipur|vijayawada|trivandrum|goa|panaji")
# Nationwide: every city/alias in livefeed.location joins the legacy list. "Salem" stays out: bare it is far more often Salem, USA.
_NEW = sorted({re.escape(a) for a in _loc.CITY_ALIASES if a not in ("salem", "ncr", "delhi ncr", "nct of delhi")} - set(CITIES.split("|")), key=len, reverse=True)
CITIES = CITIES + "|" + "|".join(_NEW)
STATE_RE = re.compile(r"(?<![\w-])(" + "|".join(sorted((re.escape(k) for k in _loc.STATE_ALIASES if k not in ("delhi", "goa")), key=len, reverse=True)) + r")(?![\w-])", re.I)
INDIA_RE = re.compile(rf"\b(india|{CITIES})\b", re.I)
CITY_RE = re.compile(rf"\b({CITIES})\b", re.I)
WORD_INDIA = re.compile(r"\bindia\b", re.I)
_COUNTRIES = (r"pakistan|united states|usa|u\.s\.a?|united kingdom|england|scotland|canada|germany|france|singapore|"
              r"australia|uae|united arab emirates|bangladesh|nepal|sri lanka|ireland|netherlands|spain|brazil|mexico|japan|"
              r"china|indonesia|philippines|poland|israel|italy|sweden|switzerland|south africa|malaysia|thailand|vietnam|"
              r"saudi arabia|new zealand|portugal|romania|ukraine|turkey|egypt|nigeria|kenya|argentina|colombia|chile|"
              r"hong kong|korea|taiwan|denmark|norway|finland|austria|belgium|czech\w*|hungary|greece")
OTHER_COUNTRY = re.compile(rf"\b(?i:{_COUNTRIES})\b|\b(?:US|UK)\b")
# "Delhi, NY" is a town in New York, not India: a city token followed by a US state/territory code or name is not India.
_STATES = ("AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|"
           "OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY")
US_STATE = re.compile(rf"\b(?i:{CITIES})\b\s*,\s*(?:(?:{_STATES})\b|(?i:alabama|alaska|arizona|arkansas|california|colorado|"
                      r"connecticut|florida|georgia|illinois|indiana|iowa|kansas|kentucky|louisiana|maryland|massachusetts|michigan|"
                      r"minnesota|missouri|nebraska|nevada|new jersey|new mexico|new york|north carolina|ohio|oklahoma|oregon|"
                      r"pennsylvania|tennessee|texas|utah|virginia|washington|wisconsin|ontario|british columbia|quebec|alberta)\b)")
CITY_COUNTRY = re.compile(rf"\b(?i:{CITIES})\b\s*,\s*(?i:{_COUNTRIES})\b")  # "Hyderabad, Pakistan"
SPLIT_RE = re.compile(r"[;|\n]| / | or ")
# UT names that contain a city name: "Jammu and Kashmir" is a region, not the city Jammu; "Daman and Diu" likewise.
_UT_NAME = re.compile(r"\b(?:jammu\s*(?:and|&)\s*kashmir|dadra\s*(?:and|&)\s*nagar\s*haveli(?:\s*(?:and|&)\s*daman\s*(?:and|&)\s*diu)?|daman\s*(?:and|&)\s*diu)\b", re.I)
MAXLEN = 200


class Result(list):
    """List of parsed India jobs + response diagnostics (unpacks like the old (jobs, name) tuple's first item)."""
    listed = 0   # entries the board returned (any country)
    bad = 0      # structurally malformed entries
    skipped = 0  # bad + non-https + untrusted-host entries
    closed = 0   # explicitly closed/unlisted/past-deadline entries
    closed_ids = frozenset()  # their requisition ids: such a vacancy must never be restored from the previous snapshot
    conflicts = 0  # entries whose structured country and location text disagree (flagged, not published)
    # `bad > 0` means the response is INCOMPLETE: a malformed entry might be a still-open job, so absence from this
    # response is not proof of expiry (run.py keeps last-known-good jobs for the board).


def html_to_text(s):
    s = html.unescape(s or "")  # Greenhouse content is HTML-escaped
    s = re.sub(r"<[^>]*>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


_DROP = re.compile(r"<(script|style)\b[^>]*>.*?(?:</\1\s*>|$)", re.I | re.S)
_BLOCK = re.compile(r"</?(?:p|div|li|ul|ol|h[1-6]|br|tr|table|section|article)\b[^>]*>", re.I)
SUMMARY_MAX, DETAILS_MAX = 220, 1500


def to_paragraphs(s):
    """HTML (possibly escaped) or plain text -> plain text; block boundaries become blank lines. Never contains tags."""
    s = _DROP.sub(" ", html.unescape(s or ""))
    s = re.sub(r"<[^>]*>", " ", _BLOCK.sub("\n\n", s))
    s = _DROP.sub(" ", html.unescape(s))  # second unescape (Greenhouse is escaped once, text entities once more)
    s = re.sub(r"<[^>]*>", " ", s)
    paras = (re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n|\n", s))
    return "\n\n".join(p for p in paras if p)


def _clip(s, n):
    """Truncate to <= n chars on a word boundary with an ellipsis."""
    if len(s) <= n:
        return s
    cut = s[:n - 1]
    if not s[n - 1].isspace() and any(c.isspace() for c in cut):
        cut = re.sub(r"\s+\S*$", "", cut)
    return cut.rstrip(" ,;:.-\n") + "\u2026"


def _self_conflict(seg):
    """One location string that claims India AND a non-India place ("Delhi, NY, India", "Hyderabad, Pakistan, India")."""
    return bool(WORD_INDIA.search(seg) and (US_STATE.search(seg) or CITY_COUNTRY.search(seg)))


def _seg_india(seg, override=None):
    if _self_conflict(seg):
        return False  # contradictory evidence is never resolved by precedence; conflicts() flags the vacancy
    if override is not None:
        return override
    if WORD_INDIA.search(seg):
        return True
    if OTHER_COUNTRY.search(seg) or US_STATE.search(seg):
        return False
    return bool(CITY_RE.search(seg) or STATE_RE.search(seg))


def conflicts(pairs):
    """True when structured country metadata and the location text disagree about India: metadata says India but the text
    names another country ('London, UK'), or metadata says not-India but the text says India. Such a vacancy is flagged
    and not published: neither source is trusted enough to invent a location."""
    for text, ov in pairs:
        for x in SPLIT_RE.split(text or ""):
            if _self_conflict(x):
                return True
            if ov is True and (OTHER_COUNTRY.search(x) or US_STATE.search(x)) and not WORD_INDIA.search(x):
                return True
            if ov is False and WORD_INDIA.search(x):
                return True
    return False


def is_india(text):
    return bool(text) and any(_seg_india(x) for x in SPLIT_RE.split(text))


def _canon(name):
    """Legacy canonical name first (keeps published ids/cities stable); the nationwide module names any city the legacy table lacks."""
    n = normalize_city(name)
    return n if n != name.strip().title() else _loc.CITY_ALIASES.get(name.strip().lower(), n)


def india_cities(pairs):
    """pairs: [(text, is_india_override|None)] -> (cities, location_text); cities empty if no India segment."""
    cities, texts, found = [], [], False
    for text, ov in pairs:
        text = text or ""
        if any(_seg_india(x, ov) for x in SPLIT_RE.split(text)):
            found = True
            texts.append(text)
            for x in SPLIT_RE.split(text):
                if _seg_india(x, ov):
                    for m in CITY_RE.finditer(_UT_NAME.sub(" ", x)):
                        c = _canon(m.group(1))
                        if c not in cities:
                            cities.append(c)
    if not found:
        return [], ""
    loc = "; ".join(dict.fromkeys(t for t in texts if t))[:MAXLEN]
    if not cities:
        cities = ["Remote (India)" if "remote" in loc.lower() else "India"]
    if not WORD_INDIA.search(loc) and not CITY_RE.search(loc):
        loc = f"{loc}, India".strip(", ")
    return cities, loc


def city_of(text):
    c = india_cities([(text, True)])[0]
    return c[0] if c else "India"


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


_ETYPES = [(re.compile(p, re.I), n) for p, n in (
    (r"^\s*(?:full[\s_-]*time)\b", "Full-time"), (r"^\s*part[\s_-]*time\b", "Part-time"), (r"^\s*(?:intern|internship)s?\b", "Internship"),
    (r"^\s*(?:contract|contractor|fixed[\s_-]*term)\b", "Contract"), (r"^\s*(?:temp|temporary)\b", "Temporary"), (r"^\s*apprentice\w*", "Apprenticeship"))]


_BATCH = re.compile(r"\b(20\d\d)\s*(?:/\s*(20\d\d)\s*)?(?:batch|graduat\w*|pass[- ]?outs?)\b|\b(?:batch|class)\s+of\s+(20\d\d)\b|\b(?:graduat\w*|pass(?:ing|ed)?[- ]?out)\s+(?:in|of|year)?\s*(20\d\d)\b", re.I)


def graduation_batches(text):
    """Graduation years the posting EXPLICITLY names ('2025 batch', 'class of 2026', '2024/2025 pass-outs'); nothing is inferred."""
    ys = set()
    for m in _BATCH.finditer(text or ""):
        ys |= {int(g) for g in m.groups() if g}
    return sorted(y for y in ys if 2000 <= y <= 2100)


def _salary(r):
    """Lever salaryRange {min,max,currency,interval} -> display text, only when a positive amount is stated."""
    if not isinstance(r, dict):
        return None
    lo, hi, cur = r.get("min"), r.get("max"), r.get("currency")
    nums = [v for v in (lo, hi) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0]
    if not nums or not (isinstance(cur, str) and re.fullmatch(r"[A-Za-z]{3}", cur)):
        return None
    per = {"per-year-salary": "per year", "per-month-salary": "per month", "per-hour-wage": "per hour"}.get(r.get("interval"), "")
    amt = f"{int(min(nums)):,}" if len(set(nums)) == 1 else f"{int(min(nums)):,} - {int(max(nums)):,}"
    return f"{cur.upper()} {amt} {per}".strip()


def _job(native_id, title, cities, location, url, posted, desc, extra=None):
    try:  # urlsplit/.port raise ValueError on garbage like "https://[x" or ":abc"; that must not fail the whole board
        u = urlsplit(url) if isinstance(url, str) else None
        if not (u and u.scheme == "https" and u.hostname in TRUSTED_HOSTS and not u.username and not u.password
                and u.port in (None, 443)):
            return None
    except ValueError:
        return None
    job = {"native_id": str(native_id), "title": re.sub(r"\s+", " ", title).strip()[:MAXLEN], "location": location,
           "city": cities[0], "cities": cities, "country": "IN", "apply_url": url, "posted_at": iso(posted),
           "desc": re.sub(r"\s+", " ", desc).strip()}  # flat text for the classifier
    x = extra or {}
    r = _loc.resolve(location, hint=x.get("workplace"))  # states and work mode come ONLY from the source's own location/workplace text
    if r["states"]:
        job["states"] = r["states"]
    job["work_mode"] = r["mode"] or "unknown"
    et = x.get("employment_type")
    if isinstance(et, str):  # spelling variants of the SAME stated type are unified; anything unrecognised stays as the source wrote it
        for rx, name in _ETYPES:
            if rx.search(et):
                x = {**x, "employment_type": name}
                break
    batches = graduation_batches(desc)
    if batches:
        job["graduation_batches"] = batches
    dl = iso(x.get("deadline")) if x.get("deadline") else None
    if dl and dl > datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"):
        job["deadline"] = dl  # only a FUTURE deadline the source states; a passed one closes the vacancy elsewhere
    sal = _salary(x.get("salary"))
    if sal:
        job["salary"] = sal
    for k, cap in (("employment_type", 40), ("category", 60)):  # as the source states them; never derived or invented
        v = x.get(k)
        if isinstance(v, str) and v.strip() and "<" not in v:
            job[k] = re.sub(r"\s+", " ", v).strip()[:cap]
    flat = job["desc"]
    if flat:  # only real source text; omitted when the description is missing
        job["summary"] = _clip(flat, SUMMARY_MAX)
        job["details"] = _clip(desc.strip(), DETAILS_MAX)
        job["details_truncated"] = len(desc.strip()) > DETAILS_MAX  # True => `details` is an excerpt, not the full posting
    return job


def _items(data, key):
    items = (data.get(key) if isinstance(data, dict) else None) if key else data
    if (key and not isinstance(data, dict)) or (not key and not isinstance(data, list)) or not isinstance(items, list):
        raise ValueError("unexpected shape: no job list")
    res = Result()
    res.listed = len(items)
    res.closed_ids = set()
    return items, res


def _valid(j, id_k, title_k, *url_ks):
    return (isinstance(j, dict) and j.get(id_k) not in (None, "") and isinstance(j.get(title_k), str) and j[title_k].strip()
            and any(isinstance(j.get(k), str) and j[k] for k in url_ks))


def _finish(res):
    """Records are isolated: one bad record never aborts the response or hides another record's closure evidence.
    Only a response with NO structurally usable record at all is rejected (ValueError -> board treated as failed);
    otherwise `res.bad > 0` marks it incomplete (run.py suspends expiry for the board)."""
    if res.listed and res.bad >= res.listed:
        raise ValueError(f"malformed response: {res.bad}/{res.listed} entries invalid")
    return res


def _add(res, job):
    if job:
        res.append(job)
    else:
        res.skipped += 1


def _safe(f, *a):
    try:
        return bool(f(*a))
    except Exception:
        return False


def _text_closed(j, title_key, keys):
    """Stage A text evidence: title/description says filled/closed/expired. Best-effort over whatever strings exist (a
    malformed field is skipped, never fatal); independent of URL, location and every other publication field."""
    parts = [j.get(title_key)]
    for k in keys:
        v = j.get(k)
        for x in (v if isinstance(v, list) else [v]):
            parts += [x.get("text"), x.get("content")] if isinstance(x, dict) else [x]
    return any(isinstance(p, str) and _safe(lambda p=p: CLOSED.search(re.sub(r"\s+", " ", to_paragraphs(p)))) for p in parts)


def _each(items, res, evidence, valid, one):
    """Two stages per record.
    Stage A (identity + lifecycle): needs only the provider requisition id. Records authoritative closure (unlisted / past
    deadline / filled-or-closed text) regardless of Apply URL, location, title or any other publication field, and a closed
    record is NOT counted as malformed (its status is known).
    Stage B (publication): validate required fields, then parse location/URL/eligibility; any exception (malformed nested
    field, wrong type) counts that record as bad (incomplete response) and moves on."""
    for j in items:
        closed = _has_id(j) and _safe(evidence, j)
        if closed:
            res.closed += 1
            res.closed_ids.add(str(j["id"]))
            continue
        try:
            if not valid(j):
                raise ValueError("invalid record")
            one(j)
        except Exception:
            res.bad += 1
            res.skipped += 1


def _has_id(j):
    return isinstance(j, dict) and j.get("id") not in (None, "")


def parse_greenhouse(data):
    items, res = _items(data, "jobs")
    name = []

    def one(j):
        name.append((j.get("company_name") or "").strip() or None)
        loc = (j.get("location") or {}).get("name") or ""
        pairs = [(loc, None)] + [(o.get("location") or o.get("name"), None) for o in j.get("offices") or [] if isinstance(o, dict)]
        if conflicts(pairs):
            res.conflicts += 1
            return
        cities, location = india_cities(pairs)
        if cities:
            dep = next((d.get("name") for d in j.get("departments") or [] if isinstance(d, dict) and d.get("name")), None)
            _add(res, _job(j["id"], j["title"], cities, location, j["absolute_url"],
                           j.get("first_published") or j.get("updated_at"), to_paragraphs(j.get("content")),
                           {"category": dep, "deadline": j.get("application_deadline")}))

    _each(items, res, lambda j: _safe(lambda: _deadline_passed(j.get("application_deadline"))) or _text_closed(j, "title", ("content",)),
          lambda j: _valid(j, "id", "title", "absolute_url"), one)
    return _finish(res), next((n for n in name if n), None)


def _deadline_passed(v):
    t = iso(v) if v else None
    return bool(t) and t < datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_lever(data):
    items, res = _items(data, None)

    def one(j):
        cat = j.get("categories") or {}
        loc = cat.get("location") or ""
        country = j.get("country")
        ov = (str(country).upper() == "IN") if country else None
        extra = [x for x in cat.get("allLocations") or [] if isinstance(x, str) and x != loc]
        pairs = [(loc, ov)] + [(x, None) for x in extra]
        if conflicts(pairs):
            res.conflicts += 1
            return
        cities, location = india_cities(pairs)
        if not cities:
            return
        # plain-text AND HTML sources are normalised the same way (to_paragraphs strips tags/entities); HTML is the fallback
        desc = "\n\n".join(to_paragraphs(x) for x in [j.get("descriptionPlain") or j.get("description") or ""] + [
            (x.get("text") or "") + "\n\n" + (x.get("content") or "") for x in j.get("lists") or [] if isinstance(x, dict)]
            + [j.get("additionalPlain") or j.get("additional") or ""] if x)
        _add(res, _job(j["id"], j["text"], cities, location, j.get("hostedUrl") or j.get("applyUrl"), j.get("createdAt"), desc,
                       {"employment_type": cat.get("commitment"), "category": cat.get("team") or cat.get("department"),
                        "workplace": j.get("workplaceType"), "salary": j.get("salaryRange")}))

    _each(items, res, lambda j: _text_closed(j, "text", ("descriptionPlain", "description", "lists", "additionalPlain", "additional")),
          lambda j: _valid(j, "id", "text", "hostedUrl", "applyUrl"), one)
    return _finish(res), None


def _ctry(a):  # structured country of an Ashby address block: True/False/None (unknown)
    c = ((a or {}).get("postalAddress") or {}).get("addressCountry") if isinstance(a, dict) else None
    c = c.strip().lower() if isinstance(c, str) else ""
    return (c in ("india", "in")) if c else None


def parse_ashby(data):
    items, res = _items(data, "jobs")

    def one(j):
        pairs = [(j.get("location") or "", _ctry(j.get("address")))]
        for sl in j.get("secondaryLocations") or []:  # secondary locations carry their own country metadata
            pairs.append((sl.get("location", "") if isinstance(sl, dict) else str(sl), _ctry(sl.get("address")) if isinstance(sl, dict) else None))
        if conflicts(pairs):
            res.conflicts += 1
            return
        cities, location = india_cities(pairs)
        if cities:
            _add(res, _job(j["id"], j["title"], cities, location, j.get("jobUrl") or j.get("applyUrl"),
                           j.get("publishedAt"), to_paragraphs(j.get("descriptionPlain") or j.get("descriptionHtml")),
                           {"employment_type": j.get("employmentType"), "category": j.get("department") or j.get("team"),
                            "workplace": j.get("workplaceType") or ("Remote" if j.get("isRemote") is True else None)}))

    _each(items, res, lambda j: j.get("isListed") is False or _text_closed(j, "title", ("descriptionPlain", "descriptionHtml")),
          lambda j: _valid(j, "id", "title", "jobUrl", "applyUrl"), one)
    return _finish(res), None


def parse_smartrecruiters(data):
    """SmartRecruiters: the list (India only, server-side) carries location/level; `_detail` (fetched for promising postings only)
    carries the description, the official posting URL and `active`. A posting without detail is NOT published (nothing to verify)."""
    items, res = _items(data, "content")

    def one(j):
        d = j.get("_detail")
        if not isinstance(d, dict):
            return  # listed, India, but not promising/fetched: not verifiable, not published
        loc = j.get("location") or {}
        text = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("region")) if x)
        ctry = loc.get("country")
        pairs = [(text, (str(ctry).lower() == "in") if ctry else None)]
        if conflicts(pairs):
            res.conflicts += 1
            return
        cities, location = india_cities(pairs)
        if not cities:
            return
        secs = (d.get("jobAd") or {}).get("sections") or {}
        desc = "\n\n".join(to_paragraphs((secs.get(k) or {}).get("text") or "")
                            for k in ("jobDescription", "qualifications", "additionalInformation") if isinstance(secs.get(k), dict))
        _add(res, _job(j["id"], j["name"], cities, location, d.get("postingUrl"), j.get("releasedDate"), desc,
                       {"employment_type": (j.get("typeOfEmployment") or {}).get("label"), "category": (j.get("function") or {}).get("label"),
                        "workplace": "Remote" if loc.get("remote") is True else "Hybrid" if loc.get("hybrid") is True else None}))

    _each(items, res, lambda j: (isinstance(j.get("_detail"), dict) and j["_detail"].get("active") is False)
          or _text_closed(j.get("_detail") or {}, "name", ()),
          lambda j: isinstance(j, dict) and j.get("id") not in (None, "") and isinstance(j.get("name"), str) and j["name"].strip(), one)
    _finish(res)
    res.bad += int(data.get("truncated") or 0)  # postings we could not read: incomplete response, never proof of expiry (not part of the all-bad check)
    return res, None


PARSERS = {"greenhouse": parse_greenhouse, "lever": parse_lever, "ashby": parse_ashby, "smartrecruiters": parse_smartrecruiters}
