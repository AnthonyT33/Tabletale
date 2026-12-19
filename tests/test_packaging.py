"""Packaging contract: pyproject.toml, the single uv.lock and setup.bat.

Runs on CPU Linux, never downloads a wheel, and reads setup.bat in text mode
so a CRLF checkout behaves like an LF one.
"""
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
from packaging.markers import Marker
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]

CU126_SUFFIX = "/whl/cu126"
CPU_SUFFIX = "/whl/cpu"

WINDOWS_ENVS = [
    {
        "sys_platform": "win32",
        "platform_system": "Windows",
        "os_name": "nt",
        "platform_machine": "AMD64",
        "platform_python_implementation": "CPython",
        "python_full_version": full,
        "python_version": full.rsplit(".", 1)[0],
    }
    for full in ("3.11.9", "3.12.8")
]
LINUX_ENVS = [
    {
        "sys_platform": "linux",
        "platform_system": "Linux",
        "os_name": "posix",
        "platform_machine": "x86_64",
        "platform_python_implementation": "CPython",
        "python_full_version": full,
        "python_version": full.rsplit(".", 1)[0],
    }
    for full in ("3.11.9", "3.12.8")
]


def _toml(name):
    path = ROOT / name
    assert path.is_file(), f"{name} is missing from the repo root"
    with path.open("rb") as fh:
        return tomllib.load(fh)


def _setup_lines():
    return (ROOT / "setup.bat").read_text(encoding="utf-8").splitlines()


def _requirements(project):
    return {
        canonicalize_name(r.name): r
        for r in (Requirement(s) for s in project["dependencies"])
    }


def _marker_matches(entry, env):
    marker = entry.get("marker")
    return marker is None or Marker(marker).evaluate(env)


def _lock_packages():
    lock = _toml("uv.lock")
    return lock["package"]


def _packages_named(packages, name):
    return [p for p in packages if canonicalize_name(p["name"]) == name]


def _root_package(packages):
    roots = [p for p in packages if p["source"].get("virtual") == "."]
    assert len(roots) == 1, "uv.lock must contain exactly one root project entry"
    return roots[0]


def _resolve_locked(packages, dep):
    """Find the lock entry a root dependency edge points at."""
    candidates = _packages_named(packages, canonicalize_name(dep["name"]))
    if "version" in dep:
        candidates = [p for p in candidates if p["version"] == dep["version"]]
    if "source" in dep:
        candidates = [p for p in candidates if p["source"] == dep["source"]]
    assert len(candidates) == 1, f"cannot resolve {dep['name']} edge {dep}"
    return candidates[0]


class TestPyproject:
    def test_load_bearing_pins_and_python_range_in_project_table(self):
        project = _toml("pyproject.toml")["project"]
        reqs = _requirements(project)

        expected = {
            "torch": "==2.7.1",
            "torchaudio": "==2.7.1",
            "numpy": "<2",
            "huggingface-hub": "<1.0",
            "pyannote-audio": "==3.3.2",
            "faster-whisper": ">=1.1.0",
        }
        for name, spec in expected.items():
            assert name in reqs, f"{name} missing from [project].dependencies"
            assert reqs[name].specifier == SpecifierSet(spec), name

        audio = reqs["pyaudiowpatch"]
        assert audio.marker is not None
        assert audio.marker.evaluate({"sys_platform": "win32"}) is True
        assert audio.marker.evaluate({"sys_platform": "linux"}) is False

        python = SpecifierSet(project["requires-python"])
        assert python.contains("3.11.0")
        assert python.contains("3.12.9")
        assert not python.contains("3.10.14")
        assert not python.contains("3.13.0")

    def test_torch_and_torchaudio_sources_pick_cu126_on_windows_and_cpu_on_linux(self):
        uv = _toml("pyproject.toml")["tool"]["uv"]
        indexes = {i["name"]: i for i in uv["index"]}

        for package in ("torch", "torchaudio"):
            sources = uv["sources"][package]
            for env_platform, suffix in (("win32", CU126_SUFFIX), ("linux", CPU_SUFFIX)):
                env = {"sys_platform": env_platform}
                hits = [s for s in sources if _marker_matches(s, env)]
                assert len(hits) == 1, f"{package}: {env_platform} needs exactly one source"
                index = indexes[hits[0]["index"]]
                assert index["url"].rstrip("/").endswith(suffix), (package, env_platform)
                assert index.get("explicit") is True, f"{index['name']} must be explicit"
            other = [s for s in sources if _marker_matches(s, {"sys_platform": "darwin"})]
            assert other == [], f"{package}: only win32 and linux may select a torch index"

        assert uv["package"] is False

    def test_qt_is_a_windows_only_runtime_requirement_and_only_the_essentials_package(self):
        reqs = _requirements(_toml("pyproject.toml")["project"])

        qt = reqs["pyside6-essentials"]
        assert qt.marker is not None
        assert qt.marker.evaluate({"sys_platform": "win32"}) is True
        assert qt.marker.evaluate({"sys_platform": "linux"}) is False
        assert "pyside6" not in reqs
        assert "pyside6-addons" not in reqs

    def test_keyring_is_a_windows_only_runtime_requirement(self):
        reqs = _requirements(_toml("pyproject.toml")["project"])

        keyring = reqs["keyring"]
        assert keyring.marker is not None
        assert keyring.marker.evaluate({"sys_platform": "win32"}) is True
        assert keyring.marker.evaluate({"sys_platform": "linux"}) is False
        assert Version("25.0") in keyring.specifier
        assert Version("24.3") not in keyring.specifier


class TestPytestConfig:
    def test_pytest_reads_pyproject_with_tests_dir_and_repo_root_on_path(self, pytestconfig):
        assert pytestconfig.inipath == ROOT / "pyproject.toml"
        assert pytestconfig.getini("testpaths") == ["tests"]
        assert [Path(p).resolve() for p in pytestconfig.getini("pythonpath")] == [ROOT.resolve()]

    def test_old_requirements_and_pytest_ini_are_gone(self):
        assert not (ROOT / "requirements.txt").exists()
        assert not (ROOT / "pytest.ini").exists()


class TestLock:
    def test_lock_is_up_to_date_with_pyproject(self):
        uv = os.environ.get("UV") or shutil.which("uv")
        if not uv:
            pytest.skip("uv not found via the UV env var or PATH")
        result = subprocess.run(
            [uv, "lock", "--check", "--offline"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert result.returncode == 0, result.stderr

    def test_torch_and_torchaudio_lock_cu126_for_windows_and_cpu_for_linux(self):
        packages = _lock_packages()
        root = _root_package(packages)

        for name in ("torch", "torchaudio"):
            for pkg in _packages_named(packages, name):
                assert Version(pkg["version"]).public == "2.7.1", (name, pkg["version"])

            edges = [d for d in root["dependencies"] if canonicalize_name(d["name"]) == name]
            for envs, version, suffix in (
                (WINDOWS_ENVS, "2.7.1+cu126", CU126_SUFFIX),
                (LINUX_ENVS, "2.7.1+cpu", CPU_SUFFIX),
            ):
                for env in envs:
                    applicable = [e for e in edges if _marker_matches(e, env)]
                    assert len(applicable) == 1, (name, env["sys_platform"], applicable)
                    locked = _resolve_locked(packages, applicable[0])
                    assert locked["version"] == version, (name, env["sys_platform"])
                    assert locked["source"]["registry"].rstrip("/").endswith(suffix)

        assert sorted(p["version"] for p in _packages_named(packages, "torch")) == [
            "2.7.1+cpu",
            "2.7.1+cu126",
        ]

    def test_load_bearing_pins_hold_in_the_lock_and_dev_tools_are_locked(self):
        packages = _lock_packages()

        numpys = _packages_named(packages, "numpy")
        assert numpys and all(Version(p["version"]) < Version("2") for p in numpys)

        hubs = _packages_named(packages, "huggingface-hub")
        assert hubs and all(Version(p["version"]) < Version("1.0") for p in hubs)

        pyannote = _packages_named(packages, "pyannote-audio")
        assert [p["version"] for p in pyannote] == ["3.3.2"]

        whisper = _packages_named(packages, "faster-whisper")
        assert len(whisper) == 1
        assert Version(whisper[0]["version"]) >= Version("1.1.0")

        assert _packages_named(packages, "pytest")
        assert _packages_named(packages, "ruff")

    def test_qt_locks_the_essentials_package_for_windows_only_and_never_the_addons(self):
        packages = _lock_packages()
        root = _root_package(packages)
        edges = [d for d in root["dependencies"]
                 if canonicalize_name(d["name"]) == "pyside6-essentials"]

        for env in WINDOWS_ENVS:
            applicable = [e for e in edges if _marker_matches(e, env)]
            assert len(applicable) == 1, env["sys_platform"]
            assert _resolve_locked(packages, applicable[0])["name"] == "pyside6-essentials"
        for env in LINUX_ENVS:
            assert [e for e in edges if _marker_matches(e, env)] == [], env["sys_platform"]
        assert _packages_named(packages, "pyside6-addons") == []

    def test_keyring_locks_one_root_edge_for_windows_only(self):
        packages = _lock_packages()
        root = _root_package(packages)
        edges = [d for d in root["dependencies"] if canonicalize_name(d["name"]) == "keyring"]

        for env in WINDOWS_ENVS:
            applicable = [e for e in edges if _marker_matches(e, env)]
            assert len(applicable) == 1, env["python_full_version"]
            assert _resolve_locked(packages, applicable[0])["name"] == "keyring"
        for env in LINUX_ENVS:
            assert [e for e in edges if _marker_matches(e, env)] == [], env["sys_platform"]

    def test_lock_has_no_cuda_runtime_wheels_or_triton(self):
        names = {canonicalize_name(p["name"]) for p in _lock_packages()}
        offenders = sorted(n for n in names if n.startswith("nvidia-") or n == "triton")
        assert offenders == []


class TestDevTools:
    def test_dev_group_has_pytest_and_ruff_and_runtime_dependencies_do_not(self):
        data = _toml("pyproject.toml")
        dev = {
            canonicalize_name(Requirement(s).name)
            for s in data["dependency-groups"]["dev"]
            if isinstance(s, str)
        }
        assert {"pytest", "ruff"} <= dev

        runtime = set(_requirements(data["project"]))
        assert "pytest" not in runtime
        assert "ruff" not in runtime


class TestSetupBat:
    def test_python_detection_and_not_found_message_unchanged(self):
        lines = [ln.strip() for ln in _setup_lines()]

        assert "py -3.11 --version >nul 2>&1 && set PY=py -3.11" in lines
        assert "if not defined PY py -3.12 --version >nul 2>&1 && set PY=py -3.12" in lines
        assert "echo Python 3.11 or 3.12 not found." in lines
        assert (
            'echo Install 64-bit Python 3.11 from python.org ^(tick "Add to PATH"^), '
            "then run setup.bat again."
        ) in lines

        minors = {m for ln in lines for m in re.findall(r"py -3\.(\d+)", ln)}
        assert minors == {"11", "12"}

    def test_install_installs_pinned_uv_then_locked_sync_and_no_old_install_paths(self):
        lines = [ln.strip() for ln in _setup_lines()]

        syncs = [ln for ln in lines if re.search(r"\buv(?:\.exe)?\s+sync\b", ln)]
        assert len(syncs) == 1, syncs
        tokens = syncs[0].split()
        for flag in ("--locked", "--inexact", "--no-dev", "--no-python-downloads"):
            assert flag in tokens, f"sync is missing {flag}"
        assert syncs[0].endswith("|| goto fail")

        installs = [ln for ln in lines if re.search(r"\buv==\S", ln)]
        assert len(installs) == 1, installs
        assert "pip install" in installs[0]
        assert re.search(r"\buv==\d+(?:\.\d+)+", installs[0])
        assert installs[0].endswith("|| goto fail")

        for forbidden in ("requirements.txt", "--index-url", "pip install torch"):
            assert [ln for ln in lines if forbidden in ln] == [], forbidden
        assert [ln for ln in lines if re.search(r"\buv\s+lock\b", ln)] == []

    def test_messages_kept_and_install_precedes_gpu_print_list_devices_and_fail_block(self):
        lines = [ln.strip() for ln in _setup_lines()]

        gpu = (
            """python -c "import torch; print('GPU:', torch.cuda.get_device_name(0) """
            """if torch.cuda.is_available() else 'NOT FOUND (will be slow on CPU)')\""""
        )
        complete = (
            "echo Setup complete. Next: copy config.toml to config.local.toml and add your "
            "Hugging Face token (README steps 4-5), then run record.bat."
        )
        failed = "echo Setup failed. Copy the error above and send it to Claude."
        for line in (gpu, "python record.py --list-devices", complete, failed, ":fail"):
            assert lines.count(line) == 1, line

        def first(pattern):
            hits = [i for i, ln in enumerate(lines) if re.search(pattern, ln)]
            assert hits, f"no setup.bat line matches {pattern}"
            return hits[0]

        order = [
            first(r"\buv==\S"),
            first(r"\buv(?:\.exe)?\s+sync\b"),
            lines.index(gpu),
            lines.index("python record.py --list-devices"),
            lines.index(complete),
            lines.index(":fail"),
        ]
        assert order == sorted(order) and len(set(order)) == len(order)

    def test_uv_version_installed_by_setup_bat_equals_required_version_in_pyproject(self):
        installed = re.search(r"\buv==(\d+(?:\.\d+)+)", "\n".join(_setup_lines()))
        assert installed, "setup.bat does not pin uv==X"

        required = _toml("pyproject.toml")["tool"]["uv"]["required-version"]
        match = re.fullmatch(r">=\s*(\d+(?:\.\d+)+)", required)
        assert match, f"required-version must be '>=X', got {required!r}"
        assert installed.group(1) == match.group(1)
