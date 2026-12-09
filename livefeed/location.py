"""Indian location intelligence: free-text job location -> canonical cities, states/UTs, work mode, India eligibility.

Pure functions, stdlib only. Nothing is inferred beyond the text: an unknown place name yields no city, and a worldwide
remote role is NOT Indian unless India is explicitly named as eligible.
"""
import re

STATES = ["Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana", "Himachal Pradesh",
          "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha",
          "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal"]  # 28
UTS = ["Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh",
       "Lakshadweep", "Puducherry"]  # 8
REGIONS = STATES + UTS

# state/UT aliases (lower-case) -> canonical
STATE_ALIASES = {"orissa": "Odisha", "pondicherry": "Puducherry", "nct of delhi": "Delhi", "new delhi": "Delhi", "delhi ncr": "Delhi",
                 "j&k": "Jammu and Kashmir", "jammu & kashmir": "Jammu and Kashmir", "andaman & nicobar islands": "Andaman and Nicobar Islands",
                 "uttaranchal": "Uttarakhand", "tamilnadu": "Tamil Nadu", "up": None, "mp": None}
STATE_ALIASES.update({s.lower(): s for s in REGIONS})
_DN = "Dadra and Nagar Haveli and Daman and Diu"
STATE_ALIASES.update({"dadra & nagar haveli & daman & diu": _DN, "dadra & nagar haveli": _DN, "daman & diu": _DN, "diu": _DN})
STATE_ALIASES = {k: v for k, v in STATE_ALIASES.items() if v}

# canonical city -> (state/UT, [aliases]). Coverage spans metros plus Tier 2/3 cities in every region; unknown cities are simply not matched.
_CITIES = {
    "Bengaluru": ("Karnataka", ["bangalore", "bengaluru urban", "bangalore urban"]), "Mysuru": ("Karnataka", ["mysore"]),
    "Mangaluru": ("Karnataka", ["mangalore"]), "Hubballi": ("Karnataka", ["hubli", "hubli-dharwad", "dharwad"]), "Belagavi": ("Karnataka", ["belgaum"]),
    "Mumbai": ("Maharashtra", ["bombay"]), "Navi Mumbai": ("Maharashtra", []), "Thane": ("Maharashtra", []),
    "Pune": ("Maharashtra", ["poona"]), "Pimpri-Chinchwad": ("Maharashtra", ["pimpri chinchwad"]),
    "Nagpur": ("Maharashtra", []), "Nashik": ("Maharashtra", ["nasik"]), "Aurangabad": ("Maharashtra", ["chhatrapati sambhajinagar"]),
    "Kolhapur": ("Maharashtra", []), "Solapur": ("Maharashtra", []),
    "Hyderabad": ("Telangana", ["cyberabad"]), "Secunderabad": ("Telangana", []), "Warangal": ("Telangana", []),
    "Chennai": ("Tamil Nadu", ["madras"]), "Coimbatore": ("Tamil Nadu", ["kovai"]), "Madurai": ("Tamil Nadu", []),
    "Tiruchirappalli": ("Tamil Nadu", ["trichy", "tiruchirapalli"]), "Salem": ("Tamil Nadu", []), "Hosur": ("Tamil Nadu", []),
    "Kochi": ("Kerala", ["cochin", "ernakulam"]), "Thiruvananthapuram": ("Kerala", ["trivandrum"]), "Kozhikode": ("Kerala", ["calicut"]),
    "Thrissur": ("Kerala", ["trichur"]),
    "Visakhapatnam": ("Andhra Pradesh", ["vizag", "vishakhapatnam"]), "Vijayawada": ("Andhra Pradesh", []), "Guntur": ("Andhra Pradesh", []),
    "Tirupati": ("Andhra Pradesh", []), "Amaravati": ("Andhra Pradesh", []),
    "Gurugram": ("Haryana", ["gurgaon"]), "Faridabad": ("Haryana", []), "Panipat": ("Haryana", []), "Ambala": ("Haryana", []),
    "Noida": ("Uttar Pradesh", []), "Greater Noida": ("Uttar Pradesh", []), "Ghaziabad": ("Uttar Pradesh", []), "Lucknow": ("Uttar Pradesh", []),
    "Kanpur": ("Uttar Pradesh", []), "Agra": ("Uttar Pradesh", []), "Varanasi": ("Uttar Pradesh", ["banaras", "benares"]),
    "Prayagraj": ("Uttar Pradesh", ["allahabad"]), "Meerut": ("Uttar Pradesh", []), "Bareilly": ("Uttar Pradesh", []),
    "Delhi": ("Delhi", ["delhi ncr", "ncr", "nct of delhi"]), "New Delhi": ("Delhi", []),
    "Ahmedabad": ("Gujarat", []), "Surat": ("Gujarat", []), "Vadodara": ("Gujarat", ["baroda"]), "Rajkot": ("Gujarat", []),
    "Gandhinagar": ("Gujarat", ["gift city"]),
    "Jaipur": ("Rajasthan", []), "Jodhpur": ("Rajasthan", []), "Udaipur": ("Rajasthan", []), "Kota": ("Rajasthan", []),
    "Bhopal": ("Madhya Pradesh", []), "Indore": ("Madhya Pradesh", []), "Gwalior": ("Madhya Pradesh", []), "Jabalpur": ("Madhya Pradesh", []),
    "Raipur": ("Chhattisgarh", []), "Bhilai": ("Chhattisgarh", []), "Bilaspur": ("Chhattisgarh", []),
    "Kolkata": ("West Bengal", ["calcutta"]), "Howrah": ("West Bengal", []), "Siliguri": ("West Bengal", []), "Durgapur": ("West Bengal", []),
    "Bhubaneswar": ("Odisha", []), "Cuttack": ("Odisha", []), "Rourkela": ("Odisha", []),
    "Patna": ("Bihar", []), "Gaya": ("Bihar", []),
    "Ranchi": ("Jharkhand", []), "Jamshedpur": ("Jharkhand", []), "Dhanbad": ("Jharkhand", []),
    "Guwahati": ("Assam", ["gauhati"]), "Dibrugarh": ("Assam", []), "Silchar": ("Assam", []),
    "Imphal": ("Manipur", []), "Shillong": ("Meghalaya", []), "Aizawl": ("Mizoram", []), "Kohima": ("Nagaland", []),
    "Agartala": ("Tripura", []), "Gangtok": ("Sikkim", []), "Itanagar": ("Arunachal Pradesh", []),
    "Dehradun": ("Uttarakhand", []), "Haridwar": ("Uttarakhand", []), "Haldwani": ("Uttarakhand", []),
    "Shimla": ("Himachal Pradesh", []), "Solan": ("Himachal Pradesh", []), "Baddi": ("Himachal Pradesh", []),
    "Chandigarh": ("Chandigarh", []), "Mohali": ("Punjab", ["sahibzada ajit singh nagar", "sas nagar"]), "Panchkula": ("Haryana", []),
    "Ludhiana": ("Punjab", []), "Amritsar": ("Punjab", []), "Jalandhar": ("Punjab", []), "Patiala": ("Punjab", []),
    "Srinagar": ("Jammu and Kashmir", []), "Jammu": ("Jammu and Kashmir", []), "Leh": ("Ladakh", []),
    "Panaji": ("Goa", ["panjim", "goa"]), "Margao": ("Goa", ["madgaon"]),
    "Puducherry": ("Puducherry", ["pondicherry"]), "Port Blair": ("Andaman and Nicobar Islands", []),
    "Silvassa": ("Dadra and Nagar Haveli and Daman and Diu", []), "Daman": ("Dadra and Nagar Haveli and Daman and Diu", []),
    "Kavaratti": ("Lakshadweep", []),
}
CITY_STATE = {c: v[0] for c, v in _CITIES.items()}
CITY_ALIASES = {}
for _c, (_s, _al) in _CITIES.items():
    CITY_ALIASES[_c.lower()] = _c
    for _a in _al:
        CITY_ALIASES.setdefault(_a, _c)  # first canonical wins: 'new delhi' -> Delhi, 'goa' -> Panaji only if no state match first
CITY_ALIASES["goa"] = "Panaji"
for _k in ("delhi ncr", "ncr", "nct of delhi"):
    CITY_ALIASES[_k] = "Delhi"

_COUNTRIES = ("pakistan|united states|usa|u\\.s\\.a?|united kingdom|england|scotland|wales|canada|germany|france|singapore|australia|ireland|"
              "netherlands|spain|italy|poland|sweden|norway|denmark|finland|switzerland|brazil|mexico|japan|china|korea|israel|"
              "united arab emirates|uae|dubai|saudi arabia|qatar|south africa|nigeria|kenya|egypt|philippines|indonesia|malaysia|"
              "vietnam|thailand|bangladesh|sri lanka|nepal|new zealand|argentina|colombia|chile|portugal|romania|ukraine|turkey")
OTHER_COUNTRY = re.compile(rf"\b(?i:{_COUNTRIES})\b|\b(?:US|UK)\b")
INDIA = re.compile(r"\bindia\b", re.I)
_ALT = "|".join(sorted({re.escape(a) for a in list(CITY_ALIASES) + list(STATE_ALIASES)}, key=len, reverse=True))
PLACE = re.compile(rf"(?<![\w-])({_ALT})(?![\w-])", re.I)
SPLIT = re.compile(r"[;|\n]|\s/\s|\bor\b|\band\b(?=\s+[A-Z])")
REMOTE = re.compile(r"\b(remote|work from home|wfh|anywhere|work from anywhere|distributed)\b", re.I)
HYBRID = re.compile(r"\bhybrid\b", re.I)
ONSITE = re.compile(r"\b(on[- ]?site|in[- ]office|office[- ]based|onsite)\b", re.I)
WORLDWIDE = re.compile(r"\b(worldwide|global(?:ly)?|anywhere in the world|any ?where|emea|apac|americas)\b", re.I)


def work_mode(text, hint=None):
    """'remote' | 'hybrid' | 'onsite' | None. hint: a structured workplace type from the source ('Remote', 'Hybrid', 'OnSite')."""
    for v in (hint, text):
        v = v or ""
        if HYBRID.search(v):
            return "hybrid"
        if REMOTE.search(v):
            return "remote"
        if ONSITE.search(v):
            return "onsite"
    return None


# Region names that contain "and" (J&K, Andaman and Nicobar Islands, Dadra and Nagar Haveli and Daman and Diu) must not be split into
# two places: "Jammu and Kashmir" is one UT, not the city Jammu plus an unknown "Kashmir".
_PROTECT = re.compile(r"\b(Jammu|Andaman|Dadra|Haveli|Daman)\s+and\s+(?=Kashmir|Nicobar|Nagar|Daman|Diu)", re.I)


def _segments(text):
    return [s.strip() for s in SPLIT.split(_PROTECT.sub(r"\1 & ", text or "")) if s.strip()]


def resolve(text, hint=None):
    """Free-text location -> {'cities': [...], 'states': [...], 'india': True|False|None, 'mode': ..., 'remote_india': bool}.

    A segment is Indian when it names India, or a known Indian city/state with no foreign country attached. A segment with a
    foreign country is foreign even if the city name is shared ('Hyderabad, Pakistan', 'Salem, United States').
    Worldwide remote is not Indian unless India is named. Unknown places are never guessed.
    """
    cities, states, foreign = [], [], False
    mode = work_mode(text, hint)
    india_named = bool(INDIA.search(text or ""))
    for seg in _segments(text):
        if OTHER_COUNTRY.search(seg) and not INDIA.search(seg):
            foreign = True
            continue
        hit = False
        for m in PLACE.finditer(seg):
            key = m.group(1).lower()
            c = CITY_ALIASES.get(key)
            if c and c not in cities:
                cities.append(c)
            s = CITY_STATE.get(c) if c else STATE_ALIASES.get(key)
            if s and s not in states:
                states.append(s)
            hit = True
        hit = hit or bool(INDIA.search(seg))
    if cities or states or india_named:
        india = True
    else:
        india = False if foreign else None
    remote_india = mode == "remote" and india_named and not (foreign and not cities)
    if mode == "remote" and WORLDWIDE.search(text or "") and not india_named:
        india = None if not foreign else False  # worldwide remote: not Indian unless India is explicitly eligible
        cities, states = [], []
    return {"cities": cities, "states": states, "india": india, "mode": mode, "remote_india": remote_india}


def state_of(city):
    return CITY_STATE.get(CITY_ALIASES.get((city or "").lower(), city))
