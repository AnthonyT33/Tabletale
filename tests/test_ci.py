"""CI contract: the GitHub Actions workflow, the ruff rule set and the installed env.

A hosted run cannot be executed here, so the workflow tests parse the YAML and
assert only the keys that decide what triggers CI, what token it gets and what
it installs. Nothing here imports torch or touches the network.
"""
import importlib.metadata
import shlex
import sys
import tomllib
from pathlib import Path

import pytest
import yaml
from packaging.utils import canonicalize_name
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"

INDEX_ENV_KEYS = {
    "UV_INDEX",
    "UV_INDEX_URL",
    "UV_DEFAULT_INDEX",
    "UV_EXTRA_INDEX_URL",
    "UV_TORCH_BACKEND",
    "PIP_INDEX_URL",
    "PIP_EXTRA_INDEX_URL",
}


def _workflow():
    assert WORKFLOW.is_file(), ".github/workflows/ci.yml is missing"
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(doc, dict), "ci.yml must parse to a mapping"
    return doc


def _triggers(doc):
    # YAML 1.1 parses the bare key `on` as the boolean True.
    key = "on" if "on" in doc else True
    assert key in doc, "ci.yml has no `on` trigger section"
    triggers = doc[key]
    assert isinstance(triggers, dict), "`on` must be a mapping of events"
    return triggers


def _jobs(doc):
    jobs = doc.get("jobs")
    assert isinstance(jobs, dict) and jobs, "ci.yml has no jobs"
    return jobs


def _steps(doc):
    steps = []
    for job in _jobs(doc).values():
        steps.extend(job.get("steps") or [])
    return steps


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _strings(key)
            yield from _strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _strings(item)


def _env_mappings(doc):
    yield doc.get("env") or {}
    for job in _jobs(doc).values():
        yield job.get("env") or {}
        for step in job.get("steps") or []:
            yield step.get("env") or {}


def _pyproject():
    with (ROOT / "pyproject.toml").open("rb") as fh:
        return tomllib.load(fh)


class TestWorkflow:
    def test_triggers_are_push_to_main_and_pull_request_but_never_pull_request_target(self):
        triggers = _triggers(_workflow())

        assert "pull_request" in triggers
        assert "pull_request_target" not in triggers
        assert "push" in triggers, "push trigger is missing"
        assert (triggers["push"] or {}).get("branches") == ["main"]

    def test_token_is_read_only_runners_are_linux_with_timeouts_and_hub_is_offline_without_secrets(self):
        doc = _workflow()

        assert doc.get("permissions") == {"contents": "read"}
        for name, job in _jobs(doc).items():
            assert job.get("permissions", {"contents": "read"}) == {"contents": "read"}, name
            assert job.get("runs-on") == "ubuntu-latest", name
            timeout = job.get("timeout-minutes")
            assert isinstance(timeout, int) and not isinstance(timeout, bool), name
            assert 1 <= timeout <= 30, name
        assert str((doc.get("env") or {}).get("HF_HUB_OFFLINE")) == "1"
        for text in _strings(doc):
            assert "secrets." not in text
            assert "HF_TOKEN" not in text

    def test_setup_uv_version_equals_the_uv_required_by_pyproject(self):
        required = _pyproject()["tool"]["uv"]["required-version"]
        assert required.startswith(">="), required
        expected = required[2:].strip()

        uv_steps = [
            s for s in _steps(_workflow())
            if str(s.get("uses", "")).startswith("astral-sh/setup-uv@")
        ]

        assert len(uv_steps) == 1
        assert uv_steps[0].get("with", {}).get("version") == expected

    def test_runs_locked_sync_then_ruff_then_pytest_with_no_index_overrides(self):
        doc = _workflow()

        commands = [shlex.split(s["run"]) for s in _steps(doc) if "run" in s]

        assert len(commands) == 3, commands
        assert commands[0] == ["uv", "sync", "--locked"]
        assert commands[1] == ["uv", "run", "ruff", "check", "."]
        assert commands[2][:3] == ["uv", "run", "pytest"]
        for env in _env_mappings(doc):
            assert INDEX_ENV_KEYS.isdisjoint(env), sorted(INDEX_ENV_KEYS & set(env))


class TestRuffConfig:
    def test_ruff_selects_exactly_e4_e7_e9_f_with_no_ignores_extensions_or_preview(self):
        ruff = _pyproject().get("tool", {}).get("ruff")
        assert ruff is not None, "pyproject.toml has no [tool.ruff] section"
        lint = ruff.get("lint")
        assert lint is not None and "select" in lint, "[tool.ruff.lint] select is missing"

        assert set(lint["select"]) == {"E4", "E7", "E9", "F"}
        for table in (ruff, lint):
            for key in (
                "ignore",
                "extend-ignore",
                "extend-select",
                "per-file-ignores",
                "extend-per-file-ignores",
            ):
                assert not table.get(key), f"{key} must not be set: {table.get(key)!r}"
            assert table.get("preview") is not True


class TestInstalledEnvironment:
    @pytest.mark.skipif(
        sys.platform != "linux",
        reason="the CPU-only lock applies to the Linux environment",
    )
    def test_linux_sync_installed_cpu_torch_and_no_cuda_wheels(self):
        installed = {}
        for dist in importlib.metadata.distributions():
            name = dist.metadata["Name"]
            if name:
                installed[canonicalize_name(name)] = dist.version

        for name in ("torch", "torchaudio"):
            assert name in installed, f"{name} is not installed"
            version = Version(installed[name])
            assert version.public == "2.7.1", (name, installed[name])
            assert version.local == "cpu", (name, installed[name])
        offenders = sorted(
            n for n in installed if n.startswith("nvidia-") or n == "triton"
        )
        assert offenders == []
