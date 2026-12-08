import re
from pathlib import Path

from livefeed.hosts import TRUSTED_HOSTS

HTML = (Path(__file__).parent.parent / "docs" / "index.html").read_text()


def test_single_main():
    assert len(re.findall(r"<main[\s>]", HTML)) == 1


def test_trusted_hosts_mirror():
    m = re.search(r"const TRUSTED_HOSTS = \[(.*?)\]", HTML)
    assert tuple(re.findall(r'"([^"]+)"', m.group(1))) == TRUSTED_HOSTS


def test_abort_controller():
    assert "AbortController" in HTML


def test_details_toggle_and_apply_now_markup():
    assert "innerHTML" not in HTML and "insertAdjacentHTML" not in HTML
    assert "aria-expanded" in HTML and "aria-controls" in HTML and "View full details" in HTML
    assert "Apply Now" in HTML and "noopener noreferrer" in HTML
