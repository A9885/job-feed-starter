import pytest
from livefeed.classify import classify


@pytest.mark.parametrize("title,desc,kind", [  # all SYNTHETIC
    ("Software Engineer Intern", "", "fresher"),
    ("Talent Acquisition Internship", "", "fresher"),
    ("Software Engineer, New Grad", "", "fresher"),
    ("Product Manager Intern", "needs 5 years", "years"),  # a mandatory requirement beats the intern title (round 3)
    ("Product Manager Intern", "5 years of experience is a plus", "fresher"),
    ("Internal Tools Engineer", "", "nosignal"),  # 'intern' must not match 'internal'
    ("International Sales Executive", "", "nosignal"),
    ("Backend Engineer", "Freshers can apply.", "fresher"),
    ("Backend Engineer", "This is an entry-level role.", "fresher"),
    ("Backend Engineer", "0-2 years of experience", "fresher"),
    ("Backend Engineer", "No prior experience required", "fresher"),
    ("Backend Engineer", "Graduate degree in CS preferred. Our international team.", "nosignal"),
    ("Backend Engineer", "", "nosignal"),
    ("Senior Backend Engineer", "freshers welcome", "senior"),
    ("Sr. Engineer", "", "senior"),
    ("Engineering Manager", "", "senior"),
    ("SDE III", "1 year", "senior"),
    ("Backend Engineer", "5+ years of experience", "years"),
    ("Backend Engineer", "2-4 years", "years"),
    ("Backend Engineer", "1-5 years", "years"),
    ("Backend Engineer", "1+ years of experience", "ambiguous"),
    ("Backend Engineer", "1-3 years", "ambiguous"),
    ("Junior Backend Engineer", "", "ambiguous"),
    ("Customer Support Associate", "", "ambiguous"),
])
def test_classify(title, desc, kind):
    assert classify(title, desc)[0] == kind


def test_labels_are_evidence():
    assert classify("Data Intern", "")[1] == "Internship"
    assert classify("X Engineer", "0 to 2 years")[1] == "0 to 2 years (stated)"
    assert classify("X Engineer", "entry level")[1] == "Entry level (stated in description)"
    assert classify("Associate X", "")[1] == "Junior-level title, years not stated"
