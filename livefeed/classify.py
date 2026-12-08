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
MANDATORY = re.compile(r"\b(?:requires?d?|requirements?\s*:|mandatory|must|minimum|min\.?|at least|needs?|needed|essential|compulsory)", re.I)
NOT_REQUIRED = re.compile(r"\b(?:not|n't|no)\s+(?:\w+\s+){0,2}?(?:required|needed|necessary|mandatory|essential|compulsory)\b", re.I)
CONTRACT = re.compile(r"\b(?:contract\w*|tenure|duration|period|stipend|probation|notice)\b", re.I)
# A sentence can hold opposite statements ("3 years not required, but 2 years of experience required"): each clause is judged alone.
CLAUSE = re.compile(r",?\s+(?:but|however|although|though|whereas|while|yet)\b\s*|,\s*(?=\d)", re.I)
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
    def __init__(self, m, mandatory):
        unit = 1 / 12 if m.group(3).lower().startswith("m") else 1
        self.text, self.mandatory = m.group(0), mandatory
        self.lo = float(m.group(1)) * unit
        self.hi = float(m.group(2) or m.group(1)) * unit
        self.plus = "+" in m.group(0)

    hard = property(lambda r: r.lo >= 2 or r.hi >= 5)       # 2+ years, or a range topping out at 5+
    one = property(lambda r: 1 <= r.lo < 2)                 # 1 to <2 years: not clearly entry level
    zero = property(lambda r: r.lo < 1)                     # 0..<1 year (0-2 yrs, 6 months): fresher-compatible


def _year_reqs(desc):
    """All years/months phrases that state a REQUIREMENT -> [_Req].
    Skipped: company age / team statistics (ORG without requirement words), clauses that only say 'preferred / nice
    to have / a plus', and clauses that NEGATE the requirement ('3 years of experience is not required'). Clauses are
    judged separately: '3 years not required, but 2 years of experience required' -> a mandatory 2 years."""
    out = []
    for sent in SENTENCE.split(desc):
        if ORG.search(sent) and not REQ.search(sent):
            continue
        for clause in CLAUSE.split(sent):
            if NOT_REQUIRED.search(clause) or (PREFERRED.search(clause) and not MANDATORY.search(clause)):
                continue
            for y in YEARS.finditer(clause):
                # "6 months contractual" is a contract length, not experience: months count only in an experience sentence
                if y.group(3).lower().startswith("m") and (not EXPWORD.search(sent) or CONTRACT.search(sent)):
                    continue
                out.append(_Req(y, bool(MANDATORY.search(clause))))
    return out


def qualification(title, desc):
    """Qualification wording found in the text (e.g. 'Qualified CA, MBA'), or None. Shown on the card so an eligibility
    decision keeps its requirement ('Fresher' + 'Qualified CA' is not 'any fresher')."""
    found = []
    for m in QUAL.finditer(f"{title}. {desc or ''}"):
        t = re.sub(r"\s+", " ", m.group(0)).strip()
        t = t.upper() if len(t) <= 4 else t.title().replace("Ca", "CA").replace("Icai", "ICAI")
        if t not in found:
            found.append(t)
    return ", ".join(found[:3])[:120] or None


def classify(title, desc):
    """-> (kind, experience_label) with kind in 'fresher'|'ambiguous'|'closed'|'negated'|'senior'|'years'|'nosignal'."""
    desc = desc or ""
    if CLOSED.search(title) or CLOSED.search(desc):
        return "closed", None
    if NEGATED.search(title) or NEGATED.search(desc) or NEGATED2.search(title) or NEGATED2.search(desc):
        return "negated", None
    reqs = _year_reqs(desc)
    m = TITLE_FRESHER.search(title)
    if m:
        # A MANDATORY experience requirement beats an internship/entry-level title ("Data Intern ... 3 years required").
        mand = [r for r in reqs if r.mandatory]
        if any(r.hard for r in mand):
            return "years", None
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
    one = next((r for r in reqs if r.one), None)
    mand_one = next((r for r in reqs if r.one and r.mandatory), None)
    if mand_one:  # e.g. "Freshers welcome; 18 months of experience required": the requirement overrides the fresher wording
        return "ambiguous", f"{mand_one.text} required (conflicts with fresher wording)"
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
