"""Classify a parsed job as 'fresher', 'ambiguous' or an exclusion kind. Only explicit evidence counts; when unsure,
exclude or flag ambiguous, never invent 'fresher'.

Order (first match wins):
 0. Closed: title/description says "no longer accepting applications", "position has been filled",
    "this job is closed/expired", "applications are closed" -> 'closed'. (Structured closed flags -- Ashby
    isListed=false, Greenhouse past application_deadline -- are handled in parse.py and counted the same way.)
 1. Negation: "not for freshers", "no freshers", "not looking for / not hiring / do not consider freshers",
    "not suitable for entry level (candidates)", "not an entry-level role", "freshers will not be considered",
    "freshers need not apply" -> 'negated' (excluded even if the title looks junior).
 2. Title has intern/internship/graduate/new grad/entry level/fresher/trainee/apprentice/campus/articleship/
    article assistant -> fresher, label from the title. Overrides seniority words ('Product Manager Intern') but NOT a
    mandatory experience requirement: "Intern ... minimum 3 years of experience required" -> 'years' (a requirement
    sentence with N>=2 years, an experience word, and no "preferred/nice to have/plus" wording).
 3. Title has senior|sr|staff|lead|principal|manager|director|head|vp|architect|II-IV -> excluded ('senior').
    Phrases that only contain those words are neutralised first: "Lead Generation", "Head Start",
    "Senior Citizen(s)". A real seniority title ("Lead Engineer", "Head of X") stays excluded.
 4. Years in the description: EVERY 'N+ years' / 'N-M years' / 'N years' in a sentence that is a requirement.
    Sentences about the company/team ("Founded 12 years ago", "10+ years in business", "for over 8 years we have...",
    "our team has 10 years of combined experience") are ignored UNLESS they also use requirement words
    (must/should/required/minimum/at least/candidates/looking for ...). "18+ years of age" is not experience.
    Sentences that only state a PREFERRED level ("preferred", "nice to have", "a plus", "ideally", "bonus") are ignored unless
    they also say must/required/minimum/at least. ANY remaining N>=2 or a range topping out at 5+ -> 'years' (so a later
    "4+ years required" beats an earlier "0-2 years"); otherwise min N==0 -> fresher ('0-2 years (stated)').
    "Assistant Manager" is not a seniority signal on its own (a description saying Fresher / newly qualified makes it fresher).
 5. Description says fresher(s)/entry level/new grad/recent or fresh graduate/no experience required, or explicit graduate
    eligibility (2024/2025 batch, final-year students, pursuing B.Tech/B.E/BCA/MCA/MBA/CA...) -> fresher.
 6. N==1 ('1+ year', '1-3 years'), or only 'completed B.Tech/BCA/MBA' (a degree alone says nothing about experience),
    or junior|jr|associate|early career in the title -> ambiguous, flagged.
 7. Anything else -> 'nosignal' (excluded).
Word boundaries everywhere ('intern' != 'internal'; 'graduate degree' is not a signal).
Known limits: sentence splitting is regex-based (a requirement split across sentences is missed); a sentence that mixes
company statistics with requirement words counts as a requirement (errs toward exclusion).
"""
import re

TITLE_FRESHER = re.compile(r"\b(intern|internship|graduate|new grad|entry[- ]level|fresher|trainee|apprentice|campus|"
                           r"articleship|article assistant|article trainee)\b", re.I)
PREFERRED = re.compile(r"\b(?:preferred|prefer|nice[- ]to[- ]have|good[- ]to[- ]have|a plus|plus point|bonus|desirable|desired|"
                       r"advantage|ideally|optional|not (?:mandatory|required|necessary|essential))\b", re.I)
MANDATORY = re.compile(r"\b(?:requires?d?|requirements?\s*:|mandatory|must|minimum|min\.?|at least|needs?|needed|essential|compulsory|pre-?requisites?)", re.I)
NOT_REQUIRED = re.compile(r"\b(?:not|n't|no)\s+(?:\w+\s+){0,2}?(?:required|needed|necessary|mandatory|essential|compulsory)\b", re.I)
CONTRACT = re.compile(r"\b(?:contract\w*|fixed[- ]term|temporary|tenure|duration|period|stipend|probation|notice)\b", re.I)
# Connectors that separate two experience statements in one sentence; each years expression takes its modifier
# (required / preferred / not required) only from its OWN span, i.e. the text between the nearest connectors around it.
CONNECTOR = re.compile(r"\s*(?:[;,]|\b(?:and|but|however|though|although|while|whereas|yet)\b)\s*", re.I)
EXPWORD = re.compile(r"\b(?:experience|exposure|background|working|work|industry|professional|hands[- ]on|track record)\b", re.I)
# qualification requirements worth preserving on the card ("Qualified CA", "MBA", ...); CA is case-sensitive (not "ca")
QUAL = re.compile(r"\b(?:(?:newly |recently )?qualified (?:(?-i:CA)|chartered accountants?|CMA|(?-i:CS)|company secretary)|(?-i:CA)[- ]qualified|"
                  r"chartered accountants?|ICAI|CMA|CFA|B\.?\s?Tech|M\.?\s?Tech|BCA|MCA|MBA|PGDM|B\.?\s?Com|M\.?\s?Com|B\.?\s?Sc|M\.?\s?Sc)\b|(?-i:\bCA\b)", re.I)
TITLE_SENIOR = re.compile(r"\b(senior|sr|staff|lead|principal|manager|director|head|vp|architect|ii|iii|iv)\b", re.I)
NOT_SENIOR = re.compile(r"\b(?:lead[- ]gen(?:eration)?|lead development|lead qualification|head[- ]?start|senior citizens?|"
                        r"assistant manager|asst\.? manager)\b", re.I)
TITLE_JUNIOR = re.compile(r"\b(junior|jr|associate|early career)\b", re.I)
_N = r"(\d{1,2}(?:\.\d+)?)"
YEARS = re.compile(rf"\b{_N}\s*(?:\+\s*|(?:-|\u2013|to)\s*{_N}\s*)?(years?|yrs?|months?|mos?)\b(?!\s*(?:of age|old))", re.I)
DESC_FRESHER = re.compile(r"\b(freshers?|entry[- ]level|new grads?|recent graduates?|fresh graduates?|(?:newly|recently) qualified|"
                          r"no (?:prior |previous )?(?:work )?experience (?:is )?(?:required|needed|necessary))\b", re.I)
CLOSED = re.compile(r"\b(?:no longer (?:accepting|taking) (?:any )?applications?|has been filled|"
                    r"(?:position|role|job|vacancy|opening|requisition|posting)(?: has| is| was)? (?:been |now )?(?:filled|closed|expired|cancelled)|"
                    r"applications? (?:are|is|have been) (?:now )?closed|(?:job|position|role|vacancy|posting) (?:is )?no longer available)\b", re.I)
_LEVEL = r"(?:freshers?|fresh graduates?|entry[- ]level(?:\s+(?:candidates?|applicants?|roles?|positions?))?|new grads?|recent graduates?|beginners?)"
NEGATED = re.compile(
    rf"\b(?:not|no|never)\s+(?:(?:suitable|open|meant|intended|eligible|available|applicable|designed|ideal|recommended|appropriate)\s+)?"
    rf"(?:for\s+|to\s+)?(?:any\s+)?(?:an?\s+)?{_LEVEL}\b|"
    rf"\b{_LEVEL}\b\s+(?:will\s+|need\s+|should\s+|can\s+|are\s+|is\s+)?(?:not|n't|cannot|can't|won't)\s+(?:be\s+)?"
    rf"(?:considered|eligible|apply|suitable|accepted|welcome)", re.I)
_AUX = r"(?:\bnot|n't|\bnever|\bcannot|\bno longer)"
_VERB = (r"(?:hir(?:e|ing)|consider(?:ing)?|accept(?:ing)?|entertain(?:ing)?|welcom(?:e|ing)|recruit(?:ing)?|"
         r"look(?:ing)? (?:for|to hire)|seek(?:ing)?|open to|interested in|tak(?:e|ing))")
NEGATED2 = re.compile(rf"{_AUX}\s+(?:currently\s+|actively\s+|presently\s+)?{_VERB}\s+(?:(?:for|to|any|the)\s+)*(?:an?\s+)?{_LEVEL}\b|"
                      rf"\b{_LEVEL}\b\s+(?:please\s+)?(?:do\s+not|don't|need\s+not|should\s+not|shouldn't)\s+apply", re.I)
GRAD_STRONG = re.compile(
    r"\b(?:20\d\d(?:\s*(?:,|/|&|and|or|-)\s*20\d\d)*\s+(?:batch|graduates?|pass[- ]?outs?)|(?:batch|class) of\s+20\d\d|"
    r"final[- ]year\s+(?:students?|b\.?\s?tech|engineering|undergrad\w*|graduat\w*)|"
    r"(?:currently\s+)?(?:pursuing|enrolled in)\s+(?:a\s+|an\s+|their\s+|your\s+)?(?:degree|bachelor\w*|master\w*|b\.?\s?tech|b\.?\s?e|bca|mca|mba|"
    r"b\.?\s?sc|m\.?\s?sc|b\.?\s?com|m\.?\s?tech|pgdm|ca)\b)", re.I)
GRAD_DONE = re.compile(r"\b(?:completed|completing|completion of)\s+(?:a\s+|an\s+|their\s+|your\s+)?(?:degree in\s+)?"
                       r"(?:b\.?\s?tech|b\.?\s?e|bca|mca|mba|b\.?\s?sc|b\.?\s?com|m\.?\s?tech|pgdm)\b", re.I)
SENTENCE = re.compile(r"(?<=[.!?;])\s+|\s*[•·]\s*|\s\|\s|\n")
ORG = re.compile(r"\b(?:founded|established|incorporated|since \d{4}|in business|years ago|for (?:over|more than|nearly|almost) \d+\+? years|"
                 r"years of (?:excellence|history|legacy|innovation|trust|growth|service)|"
                 r"(?:our|the) (?:team|company|firm|leadership|founders?|engineers|experts|organi[sz]ation)\b|"
                 r"we(?:'ve| have| are| has)|combined|collective|on average)", re.I)
REQ = re.compile(r"\b(?:requires?d?|requirements?|must|should|needs?|needed|minimum|at least|looking for|you (?:have|bring|possess|will have|are)|"
                 r"candidates?|applicants?|prefer(?:red)?|qualifications?|eligib\w+|ideal|expected|experience (?:of|in|with))\b", re.I)


class _Req:
    """One years/months phrase in a requirement sentence, in years (lo..hi). mandatory = the sentence says
    required/must/minimum/at least and does not negate it."""
    def __init__(self, m, mandatory, unclear=False):
        unit = 1 / 12 if m.group(3).lower().startswith("m") else 1
        self.text, self.mandatory, self.unclear = m.group(0), mandatory, unclear
        self.lo = float(m.group(1)) * unit
        self.hi = float(m.group(2) or m.group(1)) * unit
        self.plus = "+" in m.group(0)

    hard = property(lambda r: r.lo >= 2 or r.hi >= 5)       # 2+ years, or a range topping out at 5+
    one = property(lambda r: 0 < r.lo < 2)                  # any stated minimum above zero and below 2 years ("6 months", "1+ year"): not a confirmed fresher
    zero = property(lambda r: r.lo == 0)                    # a stated minimum of exactly zero ("0-2 years"): fresher-compatible


def _span(sent, ms, i):
    """Text that modifies the i-th years expression: from the nearest connector before it (not before the previous
    expression) to the nearest connector after it (not past the next expression)."""
    m = ms[i]
    lo = ms[i - 1].end() if i else 0
    hi = ms[i + 1].start() if i + 1 < len(ms) else len(sent)
    before = [c for c in CONNECTOR.finditer(sent, lo, m.start()) if c.end() <= m.start()]
    after = next((c for c in CONNECTOR.finditer(sent, m.end(), hi)), None)
    return sent[before[-1].end() if before else lo: after.start() if after else hi]


_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
          "twelve": 12, "eighteen": 18, "twenty-four": 24, "twenty four": 24, "thirty-six": 36, "thirty six": 36, "fifteen": 15}
_NUMW = "|".join(sorted(map(re.escape, _WORDS), key=len, reverse=True))
_UNIT = r"(?:years?|yrs?|months?|mos?)\b"
_WRITTEN = re.compile(rf"\b({_NUMW})(?:(\s*(?:-|\u2013|to)\s*)({_NUMW}))?([\s-]*(?:\+|plus|or more)?\s*[\s-]*{_UNIT})", re.I)
_A_UNIT = re.compile(r"\b(?:a|an)\s+(year|month)(?=\s+(?:of|or more of)\b)", re.I)


def normalize_numbers(text):
    """'six months', 'one to two years', 'a year of experience', 'six-month' -> digits, so the numeric rules apply."""
    num = lambda w: str(_WORDS[w.lower()])
    text = _WRITTEN.sub(lambda m: num(m.group(1)) + (m.group(2) + num(m.group(3)) if m.group(3) else "") + (" " if not m.group(4)[:1].isspace() and m.group(4)[:1] != "+" else "") + m.group(4).lstrip("-"), text or "")
    return _A_UNIT.sub(lambda m: "1 " + m.group(1), text)


# Clause-level evidence WITHOUT a number. A clause is judged alone (split at commas / and / but ...), so a preferred or
# academic clause next to a mandatory one does not hide it.
ACADEMIC = re.compile(r"\b(?:academic|acadamic|college|university|school|classroom|course ?work|capstone|thesis|dissertation|personal|side|hobby|"
                      r"self[- ]?(?:taught|learn\w*|study)|open[- ]source|projects?|volunteer\w*|hackathons?|coding (?:contests?|competitions?))\b", re.I)
PROFESSIONAL = re.compile(r"\b(?:professional|industry|work(?:ing)?|commercial|employment|full[- ]time|paid)\s+(?:\w+\s+)?experience\b|\bexperience\s+(?:in|at)\s+(?:a\s+)?(?:professional|industry|work)", re.I)
ALTERNATIVE = re.compile(r"\b(?:instead of|in lieu of|rather than|in place of|as an alternative|or equivalent)\b", re.I)
NO_REQ = re.compile(r"\bno\b[^.;]{0,25}\bexperience\b[^.;]{0,20}\b(?:required|needed|necessary)\b|\bexperience\b[^.;]{0,20}\bnot\b[^.;]{0,10}\b(?:required|needed|necessary)\b", re.I)
NO_EXP = re.compile(r"\b(?:no|without|not|neither|zero)\b[^.;]{0,25}\bexperience\b|\bexperience\b[^.;]{0,25}\b(?:not|n't)\b", re.I)
PERSONA = re.compile(r"\b(?:freshers?|candidates?|applicants?|graduates?|you|those|individuals?|people|students?|someone|engineers?|developers?)\b"
                     r"[^.;]{0,40}?\b(?:with|having|who (?:have|has)|possess\w*)\s+(?:\w+\s+){0,3}?experience\b", re.I)


def _clause_evidence(desc):
    """-> (mandatory, unclear): the first clause that makes professional experience mandatory without a number
    ('prior professional experience is required'), and the first that mentions experience of a candidate in an unqualified,
    unclear way ('Freshers with experience in software development'). Academic/personal-project, preferred, negated and
    numeric clauses are not evidence here (numbers are judged by _year_reqs)."""
    mand = unclear = None
    for sent in SENTENCE.split(desc):
        if ORG.search(sent) and not REQ.search(sent):
            continue
        for c in CONNECTOR.split(sent):
            if not re.search(r"\bexperience\b", c, re.I) or YEARS.search(c) or NO_EXP.search(c) or NOT_REQUIRED.search(c):
                continue
            professional = PROFESSIONAL.search(c)
            required = MANDATORY.search(c)
            if PREFERRED.search(c) and not (professional and required):
                continue
            # The word "project" never hides an explicit PROFESSIONAL-experience requirement ("... required for this project");
            # only an academic/personal-project clause WITHOUT professional wording, or one that offers the project as an
            # alternative ("project experience is accepted instead of professional experience"), is exempt.
            if ACADEMIC.search(c) and (not professional or ALTERNATIVE.search(c)):
                continue
            if required:
                mand = mand or c.strip()
            elif PERSONA.search(c):
                unclear = unclear or c.strip()
    return mand, unclear


def _year_reqs(desc):
    """All years/months phrases that state a requirement -> [_Req], each judged by its OWN modifier span:
    negated ('3 years not required') and preferred-only ('3 years preferred') expressions are dropped; the rest are
    mandatory (required/must/minimum/at least) or merely stated. A span that is both negated and mandatory
    ('minimum 3 years ... is not required') is unclear: the expression is kept with unclear=True and the classifier
    never confirms a fresher on that evidence. Company age / team statistics (ORG without requirement words) are skipped."""
    out = []
    for sent in SENTENCE.split(desc):
        if ORG.search(sent) and not REQ.search(sent):
            continue
        ms = list(YEARS.finditer(sent))
        for i, y in enumerate(ms):
            span = _span(sent, ms, i)
            neg = NOT_REQUIRED.search(span)
            mand = MANDATORY.search(NOT_REQUIRED.sub(" ", span))
            if ACADEMIC.search(span) and not re.search(r"\bprofessional\b", span, re.I):
                continue  # "6 months through personal projects" is not professional experience
            if neg and not mand:
                continue
            if not neg and PREFERRED.search(span) and not mand:
                continue
            # "6 months contractual" is a contract length, not experience: months count only in an experience sentence
            # (contract wording only counts when it is in THIS expression's own span, not elsewhere in the sentence)
            if y.group(3).lower().startswith("m") and (not EXPWORD.search(sent) or CONTRACT.search(span)):
                continue
            out.append(_Req(y, bool(mand), unclear=bool(neg and mand)))
    return out


# --- qualifications: required / preferred / alternative / unspecified -----------------------------------------------------------------------
# A degree is only called REQUIRED when the posting says so (a requirement marker next to it, or a requirements heading above it);
# "preferred" wording wins locally; "or equivalent" keeps its alternative; a degree that is merely mentioned is 'unspecified'
# and a degree in company/team prose ("our team includes Chartered Accountants") is dropped. A bare list of degrees never becomes mandatory.
_GENERIC_DEG = r"(?:bachelor|master)(?:['\u2019]?s\s+degree|['\u2019]?s\b|\s+degree)"
_DEG = re.compile(QUAL.pattern.replace(r")\b|(?-i:\bCA\b)", r"|" + _GENERIC_DEG + r")\b|(?-i:\bCA\b)", 1), re.I)
_PREFQ = re.compile(r"\b(?:prefer(?:red|ence|ably)?|nice[- ]to[- ]have|good[- ]to[- ]have|a plus|plus point|bonus|advantage|ideally|desirable|desired)\b", re.I)
_REQ_H = (r"(?:required|minimum|basic|mandatory|essential)\s+(?:qualifications?|requirements?|skills|education)|\(?mandatory\)?|requirements?\b|"
          r"what you(?:['\u2019]ll| will)? (?:need|bring)|you should have|you(?:['\u2019]ll| will) need|who you are|eligibility( criteria)?|must[- ]haves?")
_PREF_H = r"(?:preferred|desired|desirable|good|nice)[- ](?:to[- ]have )?(?:qualifications?|requirements?|skills)|bonus points?|nice[- ]to[- ]haves?|good[- ]to[- ]haves?|plus points?"
_OTHER_H = (r"about (?:us|the team|the company|the role|\w+)|benefits|what we offer|perks|why (?:join|you)|responsibilit\w+|what you(?:['\u2019]ll| will) (?:do|get)|"
            r"job description|overview|our (?:team|culture|mission)|who we are|equal opportunity")
_HEAD = re.compile(rf"(?P<pref>{_PREF_H})|(?P<req>{_REQ_H})|(?P<other>{_OTHER_H})", re.I)
_CAND = re.compile(r"\b(?:candidates?|applicants?|you|your|pursuing|completed|holding|holds?|graduat\w+|degree|fresher|freshers|pass[- ]?outs?|batch|persona|eligible)\b", re.I)
_GAP = re.compile(r"\s*(?:/|,|&|\band/or\b|\bor\b)\s*", re.I)
_ALT = re.compile(r"(?:(?!\.\s)[^;\n]){0,70}?\s+or\s+(?:an?\s+)?(?:equivalent|any other|other|comparable|similar)\b"
                  r"(?:\s+(?!(?:from|in|at|with|who|and|to|for|is|are|of|a|the|on|as|by|preferred|will|can|accepted|acceptable|welcome|considered|also)\b)[A-Za-z'\u2019-]+){0,3}", re.I)
# Negated / optional wording ("MBA is not required", "No MBA required", "MBA is optional"): a degree it governs is never mandatory.
_NW = r"(?:required|mandatory|needed|necessary|essential|compulsory|obligatory|imperative|requirements?|pre-?requisites?|must|criteri(?:on|a)|conditions?)"
_NOT = r"(?:\w*n['\u2019]t|not|never)"
_NEG = re.compile(rf"\b(?:{_NOT}\s+(?!only\b)(?:[\w'\u2019-]+\s+){{0,6}}?{_NW}|no\s+(?:[\w'\u2019-]+\s+){{0,6}}?{_NW}|{_NOT}\s+(?:\w+\s+)?(?:require[sd]?|need|expect(?:ed|s)?)|no need|optional|need not|neither|nor)\b", re.I)
_WITHOUT = re.compile(r"\bwithout\s+(?:an?\s+|any\s+|the\s+)?$", re.I)
_CANON = {"ca": "CA", "chartered accountant": "CA", "chartered accountants": "CA"}
KINDS = ("required", "alternative", "preferred", "unspecified")


def _canon_deg(t):
    t = re.sub(r"\s+", " ", t).strip()
    low = re.sub(r"^(?:newly|recently) ", "", t.lower())
    m = re.fullmatch(r"qualified (ca|chartered accountants?|cma|cs|company secretary)|(ca)[- ]qualified", low)
    if m:
        g = m.group(1) or m.group(2)
        return "Qualified " + ("CA" if g.startswith(("ca", "chartered")) else "Company Secretary" if g == "company secretary" else g.upper())
    if low in _CANON:
        return _CANON[low]
    return t.upper() if (t.isupper() or len(t) <= 4) else t[0].upper() + t[1:]


def _nearest(scope, s, e):
    """'pref' | 'req' | 'neg' for the marker closest to [s, e) within the clause, else None. 'req' markers inside a negation
    ("not required") are ignored, so a negation only ever governs its own qualification. Ties: pref, then neg, then req (never claim
    'required' when unsure). "preferred but not required" stays 'pref'."""
    negs = [m.span() for m in _NEG.finditer(scope)]
    marks = [(m.start(), m.end(), "pref") for m in _PREFQ.finditer(scope)
             if not re.search(r"\b(?:nor|not|neither|never|no|isn['\u2019]t)\s+(?:\w+\s+)?$", scope[:m.start()], re.I)] + [(a, b, "neg") for a, b in negs]   # "nor preferred" is not a preference
    marks += [(m.start(), m.end(), "req") for m in MANDATORY.finditer(scope) if not any(a <= m.start() < b for a, b in negs)]
    best = None
    for ms, me, kind in marks:
        d = 0 if ms < e and me > s else (s - me if me <= s else ms - e)
        key = (d, ("pref", "neg", "req").index(kind))
        if best is None or key < best[0]:
            best = (key, kind, ms, me)
    if best and best[1] == "neg" and any(k == "pref" and abs(ms - best[3]) <= 40 or k == "pref" and abs(me - best[2]) <= 40 for ms, me, k in marks):
        return "pref"                                 # "MBA is not required but preferred"
    return best[1] if best else None


def qualifications(title, desc):
    """[{'kind': required|alternative|preferred|unspecified, 'text': ...}], one entry per kind, strongest first, <= 80 chars each.
    Nothing is invented: every text is the posting's own wording (degree names normalised)."""
    found = {k: [] for k in KINDS}
    title, desc = title or "", desc or ""

    def add(kind, text):
        text = _canon_deg(text)[:80]
        if text and text not in found[kind]:
            found[kind].append(text)

    for m in _DEG.finditer(title):
        if not _PREFQ.search(title) and not _NEG.search(title):
            add("required", m.group(0))          # the title itself names who the role is for ("Qualified CA - Fresher", "CA pass-out 2026")
    toks = [(m.start(), m.end()) for m in _DEG.finditer(desc)]
    spans = []
    for s_, e_ in toks:
        if spans and s_ < spans[-1][1]:
            continue                           # "Bachelor's or Master's degree", "MBA/PGDM": one list, merged
        if spans and spans[-1][1] <= s_ and _GAP.fullmatch(desc[spans[-1][1]:s_]) and ")" not in desc[spans[-1][1]:s_]:
            spans[-1] = (spans[-1][0], e_, spans[-1][2] + 1)
        else:
            spans.append((s_, e_, 1))
    covered = 0
    for s_, e_, n in spans:
        if s_ < covered:
            continue                               # a token inside an alternative phrase already captured ("... (B.Tech) or any other graduation")
        ss = max((i + len(x) for x in (". ", "! ", "? ", "\n", "; ") for i in [desc.rfind(x, 0, s_)] if i != -1), default=0)
        ends = [i for i in (desc.find(x, e_) for x in (". ", "! ", "? ", "\n", "; ")) if i != -1]
        se = min(ends) if ends else len(desc)
        sent = desc[ss:se]
        masked = re.sub(r"\([^()]*\)", lambda m: m.group(0) if 0 <= m.start() + ss - e_ <= 2 and not _DEG.search(m.group(0)) else " " * len(m.group(0)), sent)  # "MBA (not required)": a parenthetical right after the span belongs to it
        alt = _ALT.match(desc, e_)
        alt = alt if alt and alt.end() <= se else None
        end = alt.end() if alt else e_
        covered = end
        inner = next(((m.start(), m.end()) for m in re.finditer(r"\(([^()]*)\)", sent) if m.start() + ss < s_ and e_ <= m.end() + ss), None)
        strength = _nearest(sent[inner[0] + 1:inner[1] - 1], s_ - ss - inner[0] - 1, e_ - ss - inner[0] - 1) if inner else None
        rs, re_ = s_ - ss, e_ - ss
        ls = max((i + 2 for i in [masked.rfind(", ", 0, rs)] if i != -1), default=0)      # the comma-delimited clause the degree sits in speaks first
        j = masked.find(", ", re_)
        strength = strength or _nearest(masked[ls:j if j != -1 else len(masked)], rs - ls, re_ - ls)
        if strength is None and _nearest(masked, rs, re_):
            strength = "neg"                       # another clause carries the marker and this one is unclear: show it neutrally, never as required
        if _WITHOUT.search(sent[:s_ - ss]):
            continue                               # "candidates without an MBA are welcome": not a qualification at all
        h = None
        for h in _HEAD.finditer(desc, max(0, s_ - 500), s_):
            pass
        ctx = h and next(k for k in ("pref", "req", "other") if h.group(k))
        if strength == "neg":
            kind = "unspecified"                   # explicitly optional / not required: mentioned, never mandatory
        elif strength == "pref" or (strength is None and ctx == "pref"):
            kind = "preferred"
        elif strength == "req" or (strength is None and ctx == "req"):
            kind = "alternative" if (n > 1 or alt) else "required"
        elif alt:
            kind = "alternative"
        elif _CAND.search(masked):
            kind = "unspecified"
        else:
            continue                               # company/team prose, not a statement about the candidate
        add(kind, desc[s_:end] if kind != "preferred" else desc[s_:e_])      # a preferred degree keeps only its own words ("MBA/PGDM")
    strong = {t for k in ("required", "alternative") for t in found[k]}
    for k in ("preferred", "unspecified"):     # never list the same credential twice, and never at a weaker strength than a stronger one
        found[k] = [t for t in found[k] if t not in strong and not (t == "CA" and "Qualified CA" in strong)]
    if "Qualified CA" in found["required"]:
        found["required"] = [t for t in found["required"] if t != "CA"]
    return [{"kind": k, "text": "; ".join(found[k])[:80]} for k in KINDS if found[k]]


QUAL_LABEL = {"required": "Requires", "alternative": "Requires (alternatives accepted)", "preferred": "Preferred", "unspecified": "Mentioned, not stated as a requirement"}


def qualification(title, desc):
    """Compact human-readable summary of qualifications(), e.g. 'Requires: Qualified CA; Preferred: MBA', or None."""
    q = qualifications(title, desc)
    return "; ".join(f"{QUAL_LABEL[x['kind']]}: {x['text']}" for x in q)[:120] or None


def classify(title, desc):
    """-> (kind, experience_label) with kind in 'fresher'|'ambiguous'|'closed'|'negated'|'senior'|'years'|'nosignal'."""
    desc, title = normalize_numbers(desc), normalize_numbers(title)
    if CLOSED.search(title) or CLOSED.search(desc):
        return "closed", None
    if NEGATED.search(title) or NEGATED.search(desc) or NEGATED2.search(title) or NEGATED2.search(desc):
        return "negated", None
    allreqs = _year_reqs(desc)
    reqs = [r for r in allreqs if not r.unclear]
    kind, label = _decide(title, desc, reqs)
    unclear = next((r for r in allreqs if r.unclear), None)
    if unclear and kind == "fresher":  # conflicting wording that cannot be resolved: flag, never confirm
        return "ambiguous", f"{unclear.text}: conflicting experience wording"
    return kind, label


def _nonnum(desc, clause):
    """Mandatory experience without a number. If the same text also says experience is NOT required, the requirements
    conflict and cannot be resolved: ambiguous (never published). Otherwise it is a plain experience requirement."""
    if NO_REQ.search(desc):
        return "ambiguous", f"conflicting experience requirements: {clause[:80]}"
    return "years", None


def _decide(title, desc, reqs):
    nonnum, unclear_exp = _clause_evidence(desc)
    m = TITLE_FRESHER.search(title)
    if m:
        # A MANDATORY experience requirement beats an internship/entry-level title ("Data Intern ... 3 years required").
        mand = [r for r in reqs if r.mandatory]
        if any(r.hard for r in mand):
            return "years", None
        if nonnum:
            return _nonnum(desc, nonnum)
        if unclear_exp:
            return "ambiguous", f"unclear experience wording: {unclear_exp[:80]}"
        unclear = next((r for r in reqs if r.hard or r.one), None)  # any stated 1+ years, required or not
        if unclear:  # conflicting or unclear evidence: flag, never confirm
            return "ambiguous", f"{unclear.text} stated, conflicts with fresher title"
        kw = m.group(1).lower()
        return "fresher", "Internship" if kw.startswith("intern") else f"{kw.capitalize()} (stated in title)"
    if TITLE_SENIOR.search(NOT_SENIOR.sub(" ", title)):
        return "senior", None
    # Any requirement of 2+ years wins, even if an earlier sentence says "0-2 years".
    if any(r.hard for r in reqs):
        return "years", None
    if nonnum:  # mandatory experience without a number beats any fresher wording
        return _nonnum(desc, nonnum)
    if unclear_exp:
        return "ambiguous", f"unclear experience wording: {unclear_exp[:80]}"
    one = next((r for r in reqs if r.one), None)
    mand_one = next((r for r in reqs if r.one and r.mandatory), None)
    if mand_one:  # e.g. "Freshers welcome; 18 months of experience required": the requirement overrides the fresher wording
        return "ambiguous", f"{mand_one.text} required (conflicts with fresher wording)"
    if one:  # strict feed: a stated 1+ year requirement is never confirmed fresher, whatever else the text says
        return "ambiguous", f"{one.text} (stated, not clearly entry level)"
    zero = next((r for r in reqs if r.zero), None)
    if zero:
        return "fresher", f"{zero.text} (stated)"
    if DESC_FRESHER.search(desc):
        return "fresher", "Entry level (stated in description)"
    if GRAD_STRONG.search(desc):
        return "fresher", "Graduate eligibility (stated in description)"
    if one:
        return "ambiguous", f"{one.text} (stated, not clearly entry level)"
    if GRAD_DONE.search(desc):
        return "ambiguous", "Graduate eligibility stated, experience not stated"
    if TITLE_JUNIOR.search(title):
        return "ambiguous", "Junior-level title, years not stated"
    return "nosignal", None
