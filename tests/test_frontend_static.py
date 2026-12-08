import re
from pathlib import Path

import json
from livefeed.hosts import ATS_HOSTS, EMPLOYER_HOSTS, TRUSTED_HOSTS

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
    assert "aria-expanded" in HTML and "aria-controls" in HTML and "full details" in HTML and "excerpt" in HTML
    assert "Apply Now" in HTML and "noopener noreferrer" in HTML


def test_apply_label_contains_visible_text_and_demo_load_does_not_rerender():
    assert "'Apply Now: '" in HTML  # accessible name starts with the visible label (WCAG 2.5.3)
    assert "details_truncated" in HTML and "applyOk" in HTML and "applyHref" in HTML


def _js_table(name):
    body = re.search(rf"const {name} = (\{{.*?\}});", HTML).group(1)
    return json.loads(re.sub(r"(\w+):", r'"\1":', body))


def test_host_tables_mirror_backend_and_union_equals_trusted():
    assert {k: tuple(v) for k, v in _js_table("ATS_HOSTS").items()} == ATS_HOSTS
    assert {k: tuple(v) for k, v in _js_table("EMPLOYER_HOSTS").items()} == EMPLOYER_HOSTS
    union = {h for v in ATS_HOSTS.values() for h in v} | {h for v in EMPLOYER_HOSTS.values() for h in v}
    assert union == set(TRUSTED_HOSTS)


def test_every_employer_host_is_bound_to_a_configured_greenhouse_board():
    cos = json.loads((Path(__file__).parent.parent / "livefeed" / "companies.json").read_text())
    boards = {c["id"] for c in cos if c["ats"] == "greenhouse"}
    assert set(EMPLOYER_HOSTS) <= boards
