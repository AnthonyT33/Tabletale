"""Structural pins for the release workflow: Actions cannot run here, so only named keys and substrings are checked."""
import re
from pathlib import Path

import pytest
import yaml
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
CI = ROOT / ".github" / "workflows" / "ci.yml"


def workflow():
    assert WORKFLOW.is_file(), ".github/workflows/release.yml is missing"
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(doc, dict)
    return doc


def triggers(doc):
    # YAML 1.1 parses the bare key `on` as the boolean True.
    return doc["on"] if "on" in doc else doc[True]


def steps(job):
    return job.get("steps") or []


def runs(job):
    return [s["run"] for s in steps(job) if "run" in s]


def uses(job):
    return [s["uses"] for s in steps(job) if "uses" in s]


def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from strings(key)
            yield from strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from strings(item)


def first_index(job, predicate):
    for i, step in enumerate(steps(job)):
        if predicate(step):
            return i
    pytest.fail("no matching step")


def run_has(text):
    return lambda step: text in str(step.get("run", ""))


def uses_action(name):
    return lambda step: str(step.get("uses", "")).startswith(name + "@")


def has_write(permissions):
    if isinstance(permissions, str):
        return "write" in permissions
    return any("write" in str(v) for v in (permissions or {}).values())


def test_triggers_are_a_version_tag_push_and_manual_dispatch_only():
    found = triggers(workflow())

    assert set(found) == {"push", "workflow_dispatch"}
    assert found["push"] == {"tags": ["v*"]}
    assert found["workflow_dispatch"] in (None, {})


def test_only_the_release_job_holds_write_and_both_jobs_are_guarded_and_bounded():
    doc = workflow()
    jobs = doc["jobs"]
    build, rel = jobs["build"], jobs["release"]

    assert doc["permissions"] == {"contents": "read"}
    assert [name for name, job in jobs.items() if has_write(job.get("permissions"))] == ["release"]
    assert rel["permissions"] == {"contents": "write"}

    assert str(build["runs-on"]).startswith("windows")
    assert "!github.event.repository.private" in str(build["if"])
    assert build.get("permissions", {"contents": "read"}) == {"contents": "read"}
    assert type(build["timeout-minutes"]) is int and 1 <= build["timeout-minutes"] <= 60

    assert "build" in ([rel["needs"]] if isinstance(rel["needs"], str) else rel["needs"])
    assert "github.event_name == 'push'" in str(rel["if"])
    assert rel["runs-on"] == "ubuntu-latest"
    assert type(rel["timeout-minutes"]) is int and 1 <= rel["timeout-minutes"] <= 15
    assert not any(u.startswith("actions/checkout") for u in uses(rel))
    assert not any("python" in r for r in runs(rel))


def test_no_secrets_no_expression_in_a_shell_and_pinned_majors_with_ci_checkout_ref():
    doc = workflow()
    build = doc["jobs"]["build"]
    ci_checkouts = {u for s in yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"].values()
                    for u in uses(s) if u.startswith("actions/checkout@")}

    everything = list(strings(doc))
    assert not any("secrets." in s or "HF_TOKEN" in s for s in everything)
    assert not any("${{" in r for job in doc["jobs"].values() for r in runs(job))
    assert not any("github.token" in s for s in strings(build))

    all_uses = [u for job in doc["jobs"].values() for u in uses(job)]
    assert all_uses
    for u in all_uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@v\d+", u), u

    checkouts = [s for job in doc["jobs"].values() for s in steps(job)
                 if str(s.get("uses", "")).startswith("actions/checkout@")]
    assert checkouts
    for step in checkouts:
        assert step["uses"] in ci_checkouts
        assert step["with"]["persist-credentials"] is False


def test_build_checks_the_ref_before_installing_inno_and_packages_before_upload():
    build = workflow()["jobs"]["build"]
    setup = first_index(build, lambda s: uses_action("actions/setup-python")(s)
                        and s.get("with", {}).get("python-version") in {"3.11", "3.12"})
    check = first_index(build, run_has("tools/release.py check"))
    choco = first_index(build, run_has("choco install innosetup"))
    built = first_index(build, run_has("tools/build_installer.py"))
    package = first_index(build, run_has("tools/release.py package"))
    upload = first_index(build, uses_action("actions/upload-artifact"))

    assert setup < check < choco < built < package < upload

    found = re.search(r"--version[= ]+[\"']?([^\s\"']+)", steps(build)[choco]["run"])
    assert found, "choco install innosetup has no --version"
    assert Version("6.3") <= Version(found.group(1)) < Version("7")


def test_release_verifies_the_checksum_then_creates_a_draft_with_the_github_token():
    rel = workflow()["jobs"]["release"]
    download = first_index(rel, uses_action("actions/download-artifact"))
    verify = first_index(rel, run_has("sha256sum --check"))
    create = first_index(rel, run_has("gh release create"))

    assert download < verify < create

    step = steps(rel)[create]
    for needle in ("--draft", "--verify-tag", "--notes-file", '"$GITHUB_REF_NAME"', ".exe.sha256"):
        assert needle in step["run"], needle
    token = (step.get("env") or {}).get("GH_TOKEN", (rel.get("env") or {}).get("GH_TOKEN"))
    assert token is not None and "github.token" in str(token)
