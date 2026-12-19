import pickle
import re
import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

LOAD_FAILED = (
    "Weights only load failed. Re-running `torch.load` with `weights_only` set to `False` will "
    "likely succeed, but it can result in arbitrary code execution.\n"
    "Unsupported global: GLOBAL {path} was not an allowed global by default. "
    "Please use `torch.serialization.add_safe_globals([x])` to allowlist this global "
    "if you trust this class/function."
)


def failure(path):
    return pickle.UnpicklingError(LOAD_FAILED.format(path=path))


@pytest.mark.parametrize("path, expected", [
    ("torch.torch_version.TorchVersion", ("torch.torch_version", "TorchVersion")),
    ("pyannote.audio.core.task.Specifications", ("pyannote.audio.core.task", "Specifications")),
])
def test_unpickling_global_returns_module_and_name_for_torch_and_pyannote_paths(path, expected):
    from core.safe_globals import unpickling_global
    assert unpickling_global(LOAD_FAILED.format(path=path)) == expected


@pytest.mark.parametrize("message", [
    LOAD_FAILED.format(path="builtins.eval"),
    LOAD_FAILED.format(path="numpy.core.multiarray._reconstruct"),
    LOAD_FAILED.format(path="torchvision.ops.Foo"),
    LOAD_FAILED.format(path="pyannote_evil.x.Y"),
    LOAD_FAILED.format(path="torch"),
    "GLOBAL builtins.eval first, then GLOBAL torch.a.B",
    "Weights only load failed for some other reason",
    "",
], ids=["builtins", "numpy", "torchvision", "lookalike-prefix", "bare-torch", "first-match-wins",
        "no-global", "empty"])
def test_unpickling_global_refuses_everything_outside_torch_and_pyannote(message):
    from core.safe_globals import unpickling_global
    assert unpickling_global(message) is None


def test_load_with_allowlist_allows_each_trusted_global_and_retries_until_the_load_succeeds():
    from core.safe_globals import load_with_allowlist
    sentinel = object()
    outcomes = [failure("torch.a.B"), failure("pyannote.c.D"), sentinel]
    calls = []

    def load():
        calls.append(1)
        outcome = outcomes[len(calls) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    allowed = []
    result = load_with_allowlist(load, lambda module, name: allowed.append((module, name)))
    assert result is sentinel
    assert allowed == [("torch.a", "B"), ("pyannote.c", "D")]
    assert len(calls) == 3


def test_load_with_allowlist_reraises_an_untrusted_global_without_allowing_or_retrying():
    from core.safe_globals import load_with_allowlist
    err = failure("builtins.exec")
    calls = []
    allowed = []

    def load():
        calls.append(1)
        raise err

    with pytest.raises(pickle.UnpicklingError) as caught:
        load_with_allowlist(load, lambda module, name: allowed.append((module, name)))
    assert caught.value is err
    assert allowed == []
    assert len(calls) == 1


def test_load_with_allowlist_gives_up_with_a_plain_message_after_ten_attempts():
    from core.safe_globals import load_with_allowlist
    calls = []

    def load():
        calls.append(1)
        assert len(calls) <= 10, "load must not be tried an 11th time"
        raise failure("torch.a.B")

    with pytest.raises(RuntimeError) as caught:
        load_with_allowlist(load, lambda module, name: None)
    assert str(caught.value) == "Couldn't load the speaker-ID model checkpoints."
    assert len(calls) == 10


def test_engines_load_pipeline_allows_the_four_known_classes_then_each_trusted_global_it_hits(
        monkeypatch):
    from core import engines

    class TorchVersion: ...
    class Specifications: ...
    class Problem: ...
    class Resolution: ...
    class Thing: ...

    allow_calls = []
    pipeline_calls = []
    sentinel = object()

    class Pipeline:
        @staticmethod
        def from_pretrained(*args, **kwargs):
            pipeline_calls.append((args, kwargs))
            if len(pipeline_calls) == 1:
                raise failure("pyannote.fakemod.Thing")
            return sentinel

    def module(name, **attrs):
        mod = types.ModuleType(name)
        vars(mod).update(attrs)
        monkeypatch.setitem(sys.modules, name, mod)
        return mod

    serialization = types.SimpleNamespace(add_safe_globals=lambda cls: allow_calls.append(list(cls)))
    module("torch", serialization=serialization)
    module("torch.torch_version", TorchVersion=TorchVersion)
    module("pyannote")
    module("pyannote.audio", Pipeline=Pipeline)
    module("pyannote.audio.core")
    module("pyannote.audio.core.task", Specifications=Specifications, Problem=Problem,
           Resolution=Resolution)
    module("pyannote.fakemod", Thing=Thing)

    assert engines.load_pipeline("tok") is sentinel
    assert allow_calls == [[TorchVersion, Specifications, Problem, Resolution], [Thing]]
    assert pipeline_calls == [(("pyannote/speaker-diarization-3.1",), {"use_auth_token": "tok"})] * 2


FORBIDDEN = [
    re.compile(r"weights_only\s*=\s*False"),
    re.compile(r"""["']weights_only["']\s*:\s*False"""),
    re.compile(r"TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"),
]


def test_no_shipped_source_turns_off_safe_checkpoint_loading():
    files = list(REPO_ROOT.glob("*.py"))
    for folder in ("core", "tools"):
        files += list((REPO_ROOT / folder).rglob("*.py"))
    assert {"process.py", "record.py"} <= {f.name for f in files}
    offenders = [f"{f.relative_to(REPO_ROOT)}: {pattern.pattern}"
                 for f in files for pattern in FORBIDDEN
                 if pattern.search(f.read_text(encoding="utf-8"))]
    assert offenders == []
