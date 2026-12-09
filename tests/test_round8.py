"""Final release remediation: experience evidence, legacy-snapshot migration (fail closed), publication paths, diagnostics."""
import json, re, shutil, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from livefeed.classify import classify, normalize_numbers, qualification
from livefeed.run import POLICY, build, load_previous, main
from scripts.snapshot_gate import needs_refresh
from scripts.validate_snapshot import check

ROOT = Path(__file__).parent.parent
LEGACY = ROOT / "tests/fixtures/legacy_live_data.json"      # the REAL production live-data snapshot taken before strict 2.0
T1 = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=1)   # real clock: the subprocess validator uses it too
CO = [{"name": "Acme", "ats": "lever", "id": "acme"}]


def lv(i, title, desc=""):
    return {"id": i, "text": title, "country": "IN", "categories": {"location": "Pune"}, "createdAt": 1790000000000,
            "hostedUrl": f"https://jobs.lever.co/acme/{i}", "descriptionPlain": desc}


# ================= P0: experience evidence
@pytest.mark.parametrize("text,want", [
    ("six months of experience", "6 months of experience"), ("One year of experience", "1 year of experience"),
    ("two years", "2 years"), ("one to two years", "1 to 2 years"), ("a year of experience", "1 year of experience"),
    ("twenty-four months", "24 months"), ("Six months+ experience", "6 months+ experience"), ("once a year", "once a year"),
])
def test_written_numbers_are_normalised(text, want):
    assert normalize_numbers(text) == want


@pytest.mark.parametrize("title,desc", [
    ("Analyst", "Freshers welcome. Six months of experience required."),
    ("Data Intern", "Minimum one year of experience is required."),
    ("Data Intern", "Two years of professional experience required."),
    ("Analyst", "Entry level. At least one year of relevant experience."),
    ("Analyst", "Freshers welcome. Prior professional experience is required."),
    ("Data Intern", "Prior professional experience is mandatory."),
    ("Graduate Trainee", "Candidates must have relevant work experience."),
    ("Analyst", "Fresh graduates may apply. Industry experience is essential."),
    ("Analyst", "Entry level role. Experience: six months to one and a half years."),
])
def test_mandatory_experience_overrides_fresher_wording_and_internship_titles(title, desc):
    assert classify(title, desc)[0] in ("years", "ambiguous"), classify(title, desc)


@pytest.mark.parametrize("title,desc", [
    ("Analyst", "Freshers welcome. Experience with academic projects is required."),
    ("Analyst", "Freshers welcome. Experience through personal projects is mandatory."),
    ("Analyst", "Freshers welcome. One year of experience through personal projects."),
    ("Analyst", "Freshers welcome. Prior professional experience is a plus."),
    ("Analyst", "Freshers welcome. Six months of experience preferred."),
    ("Analyst", "Freshers welcome. Relevant experience is nice to have."),
    ("Analyst", "Entry level. No prior experience required."),
    ("Data Intern", "Open to students with coursework experience, no professional experience needed."),
])
def test_academic_personal_and_preferred_experience_is_not_mandatory_professional_experience(title, desc):
    assert classify(title, desc)[0] == "fresher", classify(title, desc)


@pytest.mark.parametrize("title,desc", [
    ("Associate Engineer", "Entry level. Freshers with experience in software development, ideally with internships."),
    ("Engineering Intern", "Freshers with experience in software development, ideally with internships in data tools."),
    ("Analyst", "Graduates with experience in analytics are encouraged to apply."),
    ("Analyst", "We are looking for candidates having experience in operations. Freshers welcome."),
])
def test_unclear_experience_wording_is_ambiguous_never_fresher(title, desc):
    assert classify(title, desc)[0] == "ambiguous", classify(title, desc)


def test_zero_lower_bound_and_qualified_ca_fresher_are_preserved():
    assert classify("Analyst", "Entry level. 0-1 years in software development, ideally with internships.")[0] == "fresher"
    k, _ = classify("Tax Associate", "Newly qualified CA preferred. Freshers welcome.")
    assert k == "fresher" and qualification("Tax Associate", "Newly qualified CA preferred. Freshers welcome.")


def test_no_company_or_vacancy_specific_rules_in_the_classifier():
    src = (ROOT / "livefeed/classify.py").read_text().lower()
    for word in ("hevo", "paytm", "groww", "figma", "sigmoid", "cloudsek"):
        assert word not in src


def test_ambiguous_is_never_published():
    out = build(CO, {"jobs": [], "sources": [], "last_verified": None}, T1, lambda a, i: [
        lv("a", "Associate Engineer", "Freshers with experience in software development, ideally with internships."),
        lv("b", "Intern", "Prior professional experience is required."), lv("c", "Intern")])
    assert [j["id"] for j in out["jobs"]] == ["lever:acme:c"] and out["stats"]["excluded_ambiguous"] == 1


# ================= P0: versioned, fail-closed migration of the legacy production snapshot
def test_the_real_legacy_snapshot_is_detected_and_rejected_by_the_strict_validator():
    d = json.loads(LEGACY.read_text())
    assert "policy" not in d and sum(j["experience_ambiguous"] for j in d["jobs"]) > 0      # it really is the old policy
    errs = check(d)
    assert errs and "legacy snapshot" in errs[0]
    d["policy"] = POLICY                                                                      # relabelling alone must still fail
    assert any("never published" in e for e in check(d))


def test_gate_decides_refresh_for_scheduled_manual_and_push_paths(tmp_path):
    good = tmp_path / "good.json"; good.write_text((ROOT / "docs/live_jobs.json").read_text())
    for ev in ("schedule", "workflow_dispatch"):
        assert needs_refresh(ev, good) and needs_refresh(ev, LEGACY) and needs_refresh(ev, tmp_path / "missing.json")
    assert needs_refresh("push", LEGACY) is True                 # legacy production snapshot: a push must regenerate it
    assert needs_refresh("push", tmp_path / "missing.json") is True
    bad = tmp_path / "bad.json"; bad.write_text("{not json")
    assert needs_refresh("push", bad) is True
    d = json.loads(good.read_text()); d["jobs"][0]["experience_ambiguous"] = True
    amb = tmp_path / "amb.json"; amb.write_text(json.dumps(d)); assert needs_refresh("push", amb) is True


def test_push_gate_cli_with_the_legacy_snapshot_prints_true():
    out = subprocess.run([sys.executable, str(ROOT / "scripts/snapshot_gate.py"), "--event", "push", "--file", str(LEGACY)],
                         capture_output=True, text=True, check=True, cwd=ROOT).stdout.strip()
    assert out == "true"


def test_legacy_snapshot_is_regenerated_not_relabelled_end_to_end(tmp_path):
    out = tmp_path / "live_jobs.json"; shutil.copy(LEGACY, out)
    comp = tmp_path / "c.json"; comp.write_text(json.dumps(CO))
    legacy_ids = {j["id"] for j in json.loads(LEGACY.read_text())["jobs"]}
    assert load_previous(str(out))["jobs"] == []                                  # nothing carried over from the legacy file
    f = lambda a, i: [lv("fresh1", "Data Intern"), lv("amb1", "Associate Engineer", "Freshers with experience in software development.")]
    assert main(["--out", str(out), "--companies", str(comp)], now=T1, fetch=f) == 0
    new = json.loads(out.read_text())
    assert new["policy"] == POLICY and [j["id"] for j in new["jobs"]] == ["lever:acme:fresh1"]
    assert not legacy_ids & {j["id"] for j in new["jobs"]}
    assert check(new, now=T1 + timedelta(minutes=1)) == []                       # the WHOLE new snapshot validates strictly
    r = subprocess.run([sys.executable, str(ROOT / "scripts/validate_snapshot.py"), str(out)], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr


def test_if_no_valid_replacement_can_be_generated_the_run_fails_and_nothing_valid_is_staged(tmp_path):
    out = tmp_path / "live_jobs.json"; shutil.copy(LEGACY, out)
    comp = tmp_path / "c.json"; comp.write_text(json.dumps(CO))
    down = lambda a, i: (_ for _ in ()).throw(RuntimeError("HTTP 503"))
    assert main(["--out", str(out), "--companies", str(comp)], now=T1, fetch=down) == 1     # refresh step exits 1 -> job fails
    assert out.read_bytes() == LEGACY.read_bytes()                                           # file untouched ...
    r = subprocess.run([sys.executable, str(ROOT / "scripts/validate_snapshot.py"), str(out)], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 1 and "legacy snapshot" in r.stderr                               # ... and the validator would refuse to stage it


WF = (ROOT / ".github/workflows/publish.yml").read_text()


def _job(name):
    m = re.search(rf"^  {name}:\n(.*?)(?=^  \w[\w-]*:\n|\Z)", WF, re.S | re.M)
    return m.group(1)


def test_workflow_paths_schedule_manual_push_and_fail_closed_deploy():
    assert all(t in WF for t in ("schedule:", "workflow_dispatch:", "push:\n    branches: [main]"))
    refresh, deploy = _job("refresh"), _job("deploy")
    assert "if: github.ref == 'refs/heads/main'" in refresh and "scripts/snapshot_gate.py --event \"$GITHUB_EVENT_NAME\"" in refresh
    steps = refresh.split("\n      - ")[1:]
    gate = next(i for i, s in enumerate(steps) if "id: gate" in s)
    assert all("env.NEEDED == 'true'" in s for s in steps[gate + 1:]), "every step after the gate must be conditional"
    assert "needs.refresh.result == 'success' || needs.refresh.result == 'skipped'" in deploy      # a failed migration blocks the deploy
    assert "needs.refresh.outputs.ran == 'true'" in deploy
    assert "python scripts/validate_snapshot.py \"$F\" $AGE > " in deploy                          # strict validation before staging, no pipe
    assert "main-only" in deploy or "refs/heads/main" in deploy


# ================= diagnostics: aggregate only, honest about visibility
def test_diagnostics_are_aggregate_only_and_contain_no_records(tmp_path):
    comp = tmp_path / "c.json"; comp.write_text(json.dumps(CO))
    diag = tmp_path / "d.json"
    f = lambda a, i: [lv("b", "Analyst", "Freshers welcome. One year of experience required."), lv("c", "Associate Engineer",
                      "Freshers with experience in software development."), lv("a", "Data Intern")]
    assert main(["--out", str(tmp_path / "o.json"), "--companies", str(comp), "--diagnostics", str(diag)], now=T1, fetch=f) == 0
    d = json.loads(diag.read_text())
    assert d["excluded_ambiguous"] == 2 and d["by_company"] == {"Acme": 2} and sum(d["by_reason"].values()) == 2
    txt = diag.read_text()
    assert "apply_url" not in txt and "jobs.lever.co" not in txt and "Analyst" not in txt and "title" not in txt


def test_docs_do_not_call_the_diagnostics_artifact_private():
    for p in ("docs/DEPLOY.md", "LIVE_FEED.md", ".github/workflows/publish.yml", "livefeed/run.py", "tests/test_round7.py"):
        t = (ROOT / p).read_text().lower()
        assert not re.search(r"private (run )?artifact|diagnostics[^\n]{0,40}\bprivate\b", t), p
    assert "repository-read" in (ROOT / "docs/DEPLOY.md").read_text().lower() or "read access" in (ROOT / "docs/DEPLOY.md").read_text().lower()


# ================= browser behaviour (the real-browser runs are in the report); deterministic node/static checks here
HTML = (ROOT / "docs/index.html").read_text()
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def _node(js):
    return json.loads(subprocess.run(["node", "-"], input=js, capture_output=True, text=True, check=True).stdout)  # stdin: the script can exceed the argv limit on Linux


@needs_node
def test_strict_candidate_check_rejects_malformed_and_accepts_valid_empty():
    block = re.search(r"// VALIDATION-BEGIN.*?// VALIDATION-END", HTML, re.S).group(0)
    d = json.loads((ROOT / "docs/live_jobs.json").read_text())
    now = int(datetime.fromisoformat(d["generated_at"].replace("Z", "+00:00")).timestamp() * 1000) + 60000
    empty = dict(d, jobs=[], totals=dict(d["totals"], jobs=0, fresher=0, ambiguous=0, by_source={"greenhouse": 0, "lever": 0, "ashby": 0}), sources=[dict(x, count=0) for x in d["sources"]])
    cases = {"good": d, "empty": empty, "one_empty_record": dict(d, jobs=[{}]), "good_plus_empty": dict(d, jobs=d["jobs"] + [{}]),
             "legacy": {k: v for k, v in d.items() if k != "policy"}, "bad_totals": dict(d, totals=dict(d["totals"], jobs=999)),
             "ambiguous": dict(d, jobs=[dict(d["jobs"][0], experience_ambiguous=True)] + d["jobs"][1:])}
    js = block + f"\nconsole.warn = () => {{}}; const C = {json.dumps(cases)}, now = {now};\n" + \
        "console.log(JSON.stringify(Object.fromEntries(Object.entries(C).map(([k, v]) => { try { validateStrict(v, now); return [k, true]; } catch (e) { return [k, false]; } }))))"
    assert _node(js) == {"good": True, "empty": True, "one_empty_record": False, "good_plus_empty": False, "legacy": False, "bad_totals": False, "ambiguous": False}


@needs_node
def test_selected_filter_stays_visible_when_the_refreshed_data_no_longer_offers_it():
    fn = re.search(r"function fillSelect\(.*?\n\}\n", HTML, re.S).group(0)
    js = """class Option { constructor(t, v) { this.text = t; this.value = v; } }
const mk = () => ({options: [], value: '', replaceChildren(o) { this.options = [o]; }, add(o) { this.options.push(o); }});
""" + fn + """
const s = mk(), got = fillSelect(s, 'All companies', [['A', 'A (2)']], 'Gone');
const t = mk(), none = fillSelect(t, 'All', [['A', 'A']], '');
console.log(JSON.stringify({got, labels: s.options.map(o => o.text), value: s.value, none, noneLabels: t.options.map(o => o.text)}));"""
    assert _node(js) == {"got": "Gone", "labels": ["All companies", "A (2)", "Gone (0)"], "value": "Gone", "none": "", "noneLabels": ["All", "A"]}


def test_headings_drawer_and_polling_contracts_in_the_page():
    for k in ("jobs", "saved", "companies"):
        assert re.search(rf'<h1 class="ph" id="h-{k}" tabindex="-1">', HTML)
    assert len(re.findall(r"<h1[ >]", HTML)) == 4                       # hero + the three page headings, one visible per view
    assert "inert" in HTML and "BACKGROUND" in HTML and "drawerOpen() ? $('city') : $('q')" in HTML
    assert "validateStrict(raw)" in HTML and "d.updateWarning" in HTML and "legacy snapshot" in HTML
    assert HTML.index("validateStrict(raw)") < HTML.index("Object.assign(d, v, {meta: raw})")   # validate first, swap last


def test_gate_dedupes_scheduler_triggers_by_snapshot_age(tmp_path):
    """Native cron + external scheduler: refresh only when the published snapshot is older than the window; manual dispatch (no window) always refreshes."""
    d = json.loads((ROOT / "docs/live_jobs.json").read_text())
    f = tmp_path / "s.json"; f.write_text(json.dumps(d))
    gen = datetime.fromisoformat(d["generated_at"].replace("Z", "+00:00"))
    assert needs_refresh("schedule", f, 20, now=gen + timedelta(minutes=5)) is False       # fresh: the other trigger already refreshed
    assert needs_refresh("workflow_dispatch", f, 20, now=gen + timedelta(minutes=5)) is False
    assert needs_refresh("schedule", f, 20, now=gen + timedelta(minutes=25)) is True       # stale: refresh
    assert needs_refresh("workflow_dispatch", f, None, now=gen + timedelta(minutes=5)) is True   # manual: always
    f.write_text("{}")
    assert needs_refresh("schedule", f, 20, now=gen) is True                                 # invalid snapshot: refresh regardless of age
    assert needs_refresh("schedule", tmp_path / "missing.json", 20) is True


def test_scheduler_runs_with_a_skipped_refresh_do_not_redeploy_but_pushes_always_do():
    wf = (ROOT / ".github/workflows/publish.yml").read_text()
    deploy = wf[wf.index("  deploy:"):wf.index("  verify:")]
    assert "!(github.event_name != 'push' && needs.refresh.outputs.ran == 'false')" in deploy
    assert "needs: deploy" in wf[wf.index("  verify:"):]          # verify is skipped together with deploy
    assert "--min-age-min 20" in wf and "inputs.trigger" in wf and "concurrency:" in wf
