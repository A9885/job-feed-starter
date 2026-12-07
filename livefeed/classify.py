"""Classify a parsed job as 'fresher', 'ambiguous' or an exclusion kind. Only explicit evidence counts; when unsure,
exclude or flag ambiguous, never invent 'fresher'.

Order (first match wins):
 0. Closed: title/description says "no longer accepting applications", "position has been filled",
    "this job is closed/expired", "applications are closed" -> 'closed'. (Structured closed flags -- Ashby
    isListed=false, Greenhouse past application_deadline -- are handled in parse.py and counted the same way.)
 1. Negation: "not for freshers", "no freshers", "not suitable for entry level (candidates)", "not an entry-level role",
    "freshers will not be considered" -> 'negated' (excluded even if the title looks junior).
 2. Title has intern/internship/graduate/new grad/entry level/fresher/trainee/apprentice/campus/articleship/
    article assistant -> fresher, label from the title. Overrides seniority words ('Product Manager Intern').
 3. Title has senior|sr|staff|lead|principal|manager|director|head|vp|architect|II-IV -> excluded ('senior').
    Phrases that only contain those words are neutralised first: "Lead Generation", "Head Start",
    "Senior Citizen(s)". A real seniority title ("Lead Engineer", "Head of X") stays excluded.
 4. Years in the description: first 'N+ years' / 'N-M years' / 'N years' in a sentence that is a requirement.
    Sentences about the company/team ("Founded 12 years ago", "10+ years in business", "for over 8 years we have...",
    "our team has 10 years of combined experience") are ignored UNLESS they also use requirement words
    (must/should/required/minimum/at least/candidates/looking for ...). "18+ years of age" is not experience.
    N>=2 or a range topping out at 5+ -> 'years'; N==0 -> fresher ('0-2 years (stated)').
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
TITLE_SENIOR = re.compile(r"\b(senior|sr|staff|lead|principal|manager|director|head|vp|architect|ii|iii|iv)\b", re.I)
NOT_SENIOR = re.compile(r"\b(?:lead[- ]gen(?:eration)?|lead development|lead qualification|head[- ]?start|senior citizens?)\b", re.I)
TITLE_JUNIOR = re.compile(r"\b(junior|jr|associate|early career)\b", re.I)
YEARS = re.compile(r"\b(\d{1,2})\s*(?:\+\s*|(?:-|–|to)\s*(\d{1,2})\s*)?(?:years?|yrs?)\b(?!\s*(?:of age|old))", re.I)
DESC_FRESHER = re.compile(r"\b(freshers?|entry[- ]level|new grads?|recent graduates?|fresh graduates?|"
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


def _years(desc):
    """First years phrase in a sentence that states a requirement (not company age / team statistics)."""
    for s in SENTENCE.split(desc):
        y = YEARS.search(s)
        if y and not (ORG.search(s) and not REQ.search(s)):
            return y
    return None


def classify(title, desc):
    """-> (kind, experience_label) with kind in 'fresher'|'ambiguous'|'closed'|'negated'|'senior'|'years'|'nosignal'."""
    desc = desc or ""
    if CLOSED.search(title) or CLOSED.search(desc):
        return "closed", None
    if NEGATED.search(title) or NEGATED.search(desc):
        return "negated", None
    m = TITLE_FRESHER.search(title)
    if m:
        kw = m.group(1).lower()
        return "fresher", "Internship" if kw.startswith("intern") else f"{kw.capitalize()} (stated in title)"
    if TITLE_SENIOR.search(NOT_SENIOR.sub(" ", title)):
        return "senior", None
    y = _years(desc)
    n = int(y.group(1)) if y else None
    if n is not None and (n >= 2 or int(y.group(2) or 0) >= 5):
        return "years", None
    if n == 0:
        return "fresher", f"{y.group(0)} (stated)"
    if DESC_FRESHER.search(desc):
        return "fresher", "Entry level (stated in description)"
    if GRAD_STRONG.search(desc):
        return "fresher", "Graduate eligibility (stated in description)"
    if n == 1:
        return "ambiguous", f"{y.group(0)} (stated, not clearly entry level)"
    if GRAD_DONE.search(desc):
        return "ambiguous", "Graduate eligibility stated, experience not stated"
    if TITLE_JUNIOR.search(title):
        return "ambiguous", "Junior-level title, years not stated"
    return "nosignal", None
