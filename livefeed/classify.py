"""Classify a parsed job as 'fresher', 'ambiguous' or None (excluded). Only explicit evidence counts.

Order (first match wins):
 1. Title has intern/internship/graduate/new grad/entry level/fresher/trainee/apprentice/campus
    -> fresher, label from the title. This overrides seniority words like 'Manager' (e.g. 'Product
    Manager Intern') and the years check, because interns' descriptions often quote team experience.
 2. Title has senior|sr|staff|lead|principal|manager|director|head|vp|architect -> excluded.
 3. Description states 'N+ years' / 'N-M years' / 'N years'; first such match wins (same as
    jobfeed.feed.min_years: first number). N>=2 or a range topping out at 5+ ('1-5 years') -> excluded. N==0 -> fresher ('0-2 years (stated)').
 4. Description says fresher(s) / entry level / new grad / recent graduate / 'no experience required'
    -> fresher ('Entry level (stated in description)').
 5. N==1 ('1+ year', '1-3 years'), or title junior|jr|associate|early career (SDE II/III style numerals count as senior in step 2) -> ambiguous, flagged.
 6. Anything else (no experience signal) -> excluded.
Word boundaries everywhere ('intern' != 'internal'/'international'; 'graduate degree' is not a signal).
Known limits: regexes can't read negation ('not for freshers') or company-history years ('10+ years
in business'); the latter errs toward exclusion, which is the safe direction.
"""
import re

TITLE_FRESHER = re.compile(r"\b(intern|internship|graduate|new grad|entry[- ]level|fresher|trainee|apprentice|campus)\b", re.I)
TITLE_SENIOR = re.compile(r"\b(senior|sr|staff|lead|principal|manager|director|head|vp|architect|ii|iii|iv)\b", re.I)
TITLE_JUNIOR = re.compile(r"\b(junior|jr|associate|early career)\b", re.I)
YEARS = re.compile(r"\b(\d{1,2})\s*(?:\+\s*|(?:-|–|to)\s*(\d{1,2})\s*)?(?:years?|yrs?)\b", re.I)
DESC_FRESHER = re.compile(r"\b(freshers?|entry[- ]level|new grads?|recent graduates?|"
                          r"no (?:prior |previous )?(?:work )?experience (?:is )?(?:required|needed|necessary))\b", re.I)


def classify(title, desc):
    """-> (kind, experience_label) with kind in 'fresher'|'ambiguous'|'senior'|'years'|'nosignal'."""
    m = TITLE_FRESHER.search(title)
    if m:
        kw = m.group(1).lower()
        return "fresher", "Internship" if kw.startswith("intern") else f"{kw.capitalize()} (stated in title)"
    if TITLE_SENIOR.search(title):
        return "senior", None
    y = YEARS.search(desc)
    n = int(y.group(1)) if y else None
    if n is not None and (n >= 2 or int(y.group(2) or 0) >= 5):
        return "years", None
    if n == 0:
        return "fresher", f"{y.group(0)} (stated)"
    if DESC_FRESHER.search(desc):
        return "fresher", "Entry level (stated in description)"
    if n == 1:
        return "ambiguous", f"{y.group(0)} (stated, not clearly entry level)"
    if TITLE_JUNIOR.search(title):
        return "ambiguous", "Junior-level title, years not stated"
    return "nosignal", None
