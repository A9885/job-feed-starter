"""The SAME fixtures (tests/fixtures/schema_cases.json) run against the backend validator and the frontend validation block
extracted from docs/index.html and executed under node. Any disagreement, or a verdict different from the fixture, fails."""
import copy, json, os, re, shutil, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import validate_snapshot as vs  # noqa: E402

FX = json.loads((ROOT / "tests/fixtures/schema_cases.json").read_text())
NOW = datetime.strptime(FX["now"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
HTML = (ROOT / "docs/index.html").read_text()


def resolve(v):
    if isinstance(v, dict) and "$repeat" in v:
        return v["$repeat"][0] * v["$repeat"][1]
    return v


def snapshot(case):
    job = copy.deepcopy(FX["bases"][case.get("base", "lever")])
    job.update({k: resolve(v) for k, v in case.get("job_set", {}).items()})
    for k in case.get("job_unset", []):
        job.pop(k, None)
    src = job.get("source")
    src = src if src in vs.SOURCES else "lever"
    d = {"schema": 2, "generated_at": FX["now"], "last_verified": FX["now"], "last_attempt": FX["now"],
         "sources": [{"company": "Acme", "ats": src, "id": "acme",
                      "status": "ok", "count": 1, "listed": 1, "skipped": 0, "error": None, "last_ok": FX["now"]}],
         "totals": {"jobs": 1, "fresher": 1, "ambiguous": 0, "sources_ok": 1, "sources_failed": 0,
                    "by_source": {src: 1}},
         "stats": {}, "jobs": [job]}
    d.update(case.get("top_set", {}))
    for k in case.get("top_unset", []):
        d.pop(k, None)
    return d


CASES = FX["cases"]
SNAPS = [snapshot(c) for c in CASES]


def backend_valid(d):
    return vs.check(d, now=NOW) == []


def frontend_results():
    block = re.search(r"// VALIDATION-BEGIN.*?// VALIDATION-END", HTML, re.S).group(0)
    js = (block + """
const snaps = JSON.parse(require('fs').readFileSync(0, 'utf8')), now = Date.parse(%r);
console.warn = () => {};
console.log(JSON.stringify(snaps.map(d => { try { const r = validate('live', d, now); return r.skipped === 0 && r.jobs.length === d.jobs.length; } catch (e) { return false; } })));
""" % FX["now"])
    out = subprocess.run(["node", "-e", js], input=json.dumps(SNAPS), capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.parametrize("case,snap", list(zip(CASES, SNAPS)), ids=[c["name"] for c in CASES])
def test_backend_matches_fixture(case, snap):
    errs = vs.check(snap, now=NOW)
    assert (errs == []) is case["valid"], errs


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_frontend_matches_fixture_and_backend():
    got = frontend_results()
    wrong = [(c["name"], "frontend", g, "fixture", c["valid"]) for c, g in zip(CASES, got) if g is not c["valid"]]
    assert not wrong, wrong
    assert [backend_valid(s) for s in SNAPS] == got


def test_fixture_has_both_verdicts_and_enough_cases():
    assert len(CASES) >= 80 and any(c["valid"] for c in CASES) and any(not c["valid"] for c in CASES)
