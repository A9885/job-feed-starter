"""Final three corrections: professional-experience precedence, full snapshot metadata contract, drawer container."""
import json, re, shutil, subprocess
from datetime import datetime
from pathlib import Path
import pytest
from livefeed.classify import classify

ROOT = Path(__file__).parent.parent
HTML = (ROOT / "docs/index.html").read_text()
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")

EXCLUDED = ["Prior professional experience is required for this project.", "Prior professional experience is a prerequisite.",
            "Previous professional experience is mandatory.", "Professional experience is essential.",
            "Prior professional experience is required for the preferred project."]
ELIGIBLE = ["Academic project experience is accepted instead of professional experience.", "Personal projects preferred.",
            "No prior professional experience required."]


@pytest.mark.parametrize("title", ["Data Intern", "Analyst"])
@pytest.mark.parametrize("desc", EXCLUDED)
def test_explicit_professional_requirement_beats_project_wording(title, desc):
    assert classify(title, desc)[0] != "fresher", desc


@pytest.mark.parametrize("title", ["Data Intern", "Analyst"])
@pytest.mark.parametrize("desc", ELIGIBLE)
def test_project_alternative_and_no_requirement_stay_eligible(title, desc):
    assert classify(title, "Freshers welcome. " + desc)[0] == "fresher", desc  # "otherwise qualified": a fresher signal present


def test_conflicting_requirements_are_not_published():
    assert classify("Data Intern", "Prior professional experience is required. No prior experience is needed.")[0] == "ambiguous"


def test_genuine_zero_to_n_range_kept():
    assert classify("Associate Analyst", "0-2 years of experience. Freshers welcome.")[0] == "fresher"


# ---- snapshot metadata contract: shared fixtures run on both validators in test_schema_parity; here the named defects ----
def _case(name):
    return next(c for c in json.loads((ROOT / "tests/fixtures/schema_cases.json").read_text())["cases"] if c["name"].startswith(name))


@pytest.mark.parametrize("name", ["metadata: duplicate source", "metadata: inflated source count", "metadata: totals.by_source missing",
                                  "metadata: by_source inflated", "metadata: job belongs to no listed source"])
def test_metadata_defects_are_invalid_fixtures(name):
    assert _case(name)["valid"] is False


def _node(js):
    r = subprocess.run(["node", "-"], input=js, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_real_snapshot_metadata_defects_rejected_by_both_validators():
    from scripts.validate_snapshot import check
    d = json.loads((ROOT / "docs/live_jobs.json").read_text())
    now = datetime.fromisoformat(d["generated_at"].replace("Z", "+00:00"))
    s0 = d["sources"][0]
    cases = {"good": d,
             "dup": dict(d, sources=d["sources"] + [dict(s0)]),
             "inflated": dict(d, sources=[dict(s0, count=999)] + d["sources"][1:]),
             "no_by_source": dict(d, totals={k: v for k, v in d["totals"].items() if k != "by_source"}),
             "bad_sum": dict(d, totals=dict(d["totals"], by_source=dict(d["totals"]["by_source"], lever=99)))}
    py = {k: check(v, now=now) == [] for k, v in cases.items()}
    block = re.search(r"// VALIDATION-BEGIN.*?// VALIDATION-END", HTML, re.S).group(0)
    js = block + f"\nconsole.warn = () => {{}}; const C = {json.dumps(cases)}, now = {int(now.timestamp() * 1000) + 60000};\n" + \
        "console.log(JSON.stringify(Object.fromEntries(Object.entries(C).map(([k, v]) => { try { validateStrict(v, now); return [k, true]; } catch (e) { return [k, false]; } }))))"
    want = {"good": True, "dup": False, "inflated": False, "no_by_source": False, "bad_sum": False}
    assert py == want and _node(js) == want


# ---- drawer container ----
def test_drawer_is_not_an_aside_and_dialog_semantics_only_while_open():
    assert '<div id="fpanel">' in HTML and "<aside" not in HTML
    assert "setAttribute('aria-labelledby', 'h-filters')" in HTML and "removeAttribute('aria-labelledby')" in HTML
