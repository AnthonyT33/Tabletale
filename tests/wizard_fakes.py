"""Fakes and helpers shared by the wizard view-model and model-download tests.

Every fake keeps the default object repr on purpose: the token-secrecy test prints the
view-model's state, and a dataclass fake would print the token it holds.
"""
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace

from conftest import FakeClock, FakeSource

TOK = "hf_SENTINELabcd1234"
OLD = "hf_oldtoken9999"
READ = {"auth": {"accessToken": {"role": "read"}}}
FG = {"auth": {"accessToken": {"role": "fineGrained"}}}
SERVICE_USER = ("Tabletale", "huggingface")
PYANNOTE_EXTRA = "pyannote/wespeaker-voxceleb-resnet34-LM"


def gtx():
    from core.hardware import GpuInfo
    return GpuInfo("NVIDIA GeForce GTX 1060 6GB", (6, 1), 6144)


class Immediate:
    def submit(self, fn):
        future = Future()
        try:
            future.set_result(fn())
        except BaseException as exc:
            future.set_exception(exc)
        return future


class Held:
    def __init__(self):
        self.queue = []

    def submit(self, fn):
        future = Future()
        self.queue.append((fn, future))
        return future

    def run(self):
        queue, self.queue = self.queue, []
        for fn, future in queue:
            try:
                future.set_result(fn())
            except BaseException as exc:
                future.set_exception(exc)


class Browser:
    def __init__(self):
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        return True


class Probes:
    def __init__(self, gpu, cores, ram):
        self.gpu, self.cores, self.ram = gpu, cores, ram
        self.gpu_calls = 0

    def probe_gpu(self):
        self.gpu_calls += 1
        if isinstance(self.gpu, BaseException):
            raise self.gpu
        return self.gpu

    def cpu_count(self):
        return self.cores

    def probe_ram_mb(self):
        return self.ram


class FakeInstaller:
    """Scripted `(returncode, output)` outcomes, or exceptions to raise, one per run().

    The last outcome repeats once the script runs out. `calls` has one entry per run().
    """

    def __init__(self, outcomes=None):
        self.outcomes = list(outcomes) if outcomes else [(0, "")]
        self.calls = []

    def run(self):
        self.calls.append(())
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class FakeStore:
    """A dict-backed keyring; `fail` names the calls ("get", "set", "delete") that raise."""

    def __init__(self, data=None, fail=()):
        self.data = dict(data or {})
        self.fail = set(fail)
        self.log = []

    def get_password(self, service, username):
        self.log.append(("get", service, username))
        if "get" in self.fail:
            raise RuntimeError("no keyring backend")
        return self.data.get((service, username))

    def set_password(self, service, username, password):
        self.log.append(("set", service, username))
        if "set" in self.fail:
            raise RuntimeError("no keyring backend")
        self.data[(service, username)] = password

    def delete_password(self, service, username):
        self.log.append(("delete", service, username))
        if "delete" in self.fail:
            raise RuntimeError("no keyring backend")
        self.data.pop((service, username), None)

    def stored(self):
        return self.data.get(SERVICE_USER)


class FakeHub:
    """`whoami` is a dict to return or a HubError kind to raise; `fetch` maps repo to ok or a kind."""

    def __init__(self, whoami=READ, fetch=None):
        self.whoami_result = whoami
        self.fetch = dict(fetch or {})
        self.calls = []

    def whoami(self, token):
        from core.hf_token import HubError
        self.calls.append(("whoami", token))
        if isinstance(self.whoami_result, str):
            raise HubError(self.whoami_result)
        return self.whoami_result

    def fetch_config(self, repo, token):
        from core.hf_token import HubError
        self.calls.append(("fetch", repo, token))
        outcome = self.fetch.get(repo, "ok")
        if outcome != "ok":
            raise HubError(outcome)
        return "config.yaml"


class FakeFetcher:
    """`files` maps a repo to its (name, size) listing; a repo without one lists a single size-0 file.

    `fail` maps (repo, name) to an exception raised once by that fetch; `list_fail` maps a repo to
    one raised once by its listing. `during_fetch(repo, name)` runs inside every fetch. `calls`
    records ("list", repo, token) and ("fetch", repo, name, token, cache_dir) in call order.
    """

    def __init__(self, files=None, fail=None, list_fail=None, during_fetch=None):
        self.files = {repo: list(pairs) for repo, pairs in (files or {}).items()}
        self.fail = dict(fail or {})
        self.list_fail = dict(list_fail or {})
        self.during_fetch = during_fetch
        self.calls = []

    def list_files(self, repo, token):
        self.calls.append(("list", repo, token))
        if repo in self.list_fail:
            raise self.list_fail.pop(repo)
        if repo in self.files:
            return list(self.files[repo])
        return [("config.yaml" if repo.startswith("pyannote/") else "config.json", 0)]

    def fetch(self, repo, name, token, cache_dir):
        self.calls.append(("fetch", repo, name, token, cache_dir))
        if self.during_fetch is not None:
            self.during_fetch(repo, name)
        if (repo, name) in self.fail:
            raise self.fail.pop((repo, name))
        return f"{cache_dir}/{repo}/{name}"

    def fetches(self):
        return [call for call in self.calls if call[0] == "fetch"]

    def listings(self):
        return [call for call in self.calls if call[0] == "list"]


def hub_for(d_out="ok", s_out="ok", whoami=READ):
    from core.hf_token import REPOS
    return FakeHub(whoami, {REPOS[0]: d_out, REPOS[1]: s_out})


def dl():
    """The device listing most audio tests use; no saved value in a fixture equals a default."""
    from core.devices import DeviceList
    return DeviceList(("Mic Array (Realtek)", "Headset Mic", "USB Headset"),
                      ("Speakers (Realtek)", "Headphones (USB)", "USB Headset"),
                      "Mic Array (Realtek)", "Speakers (Realtek)")


class FakeAudioDeps:
    """The audio page's seams. `listing` is a DeviceList or an exception to raise.

    `make_source(mic, spk)` records the pair in `made` and returns a fresh conftest.FakeSource
    (kept in `sources`) carrying the current `open_error` and `start_error`, or raises
    `make_error`. Default object repr, like every fake here.
    """

    def __init__(self, listing=None):
        self.listing = listing if listing is not None else dl()
        self.list_calls = 0
        self.made = []
        self.sources = []
        self.make_error = None
        self.open_error = None
        self.start_error = None

    def list_devices(self):
        self.list_calls += 1
        if isinstance(self.listing, BaseException):
            raise self.listing
        return self.listing

    def make_source(self, mic, speaker):
        self.made.append((mic, speaker))
        if self.make_error is not None:
            raise self.make_error
        source = FakeSource()
        source.open_error = self.open_error
        source.start_error = self.start_error
        self.sources.append(source)
        return source

    def closes(self):
        return sum(source.log.count("close") for source in self.sources)


def build_wizard(tmp_path, mode="one", step="verify_download", *, executor=None, store=None,
                 hub=None, fetcher=None, env=None, gpu="gtx", cores=6, ram=16301, seed=None,
                 settings_dir=None, installer=None, audio=None, clock=0.0, open_url=None, on_error=None):
    """A view-model wired to fakes. `env` defaults to a PYANNOTE_CACHE inside tmp_path.

    The audio seams and the FakeClock are wired only when `audio` (a FakeAudioDeps) is given;
    `clock` is the FakeClock's start time. Without `audio` the page's listing fails as it does
    in an app with no seams.
    """
    import core.settings
    from app.wizard_vm import WizardDeps, WizardViewModel
    settings_dir = Path(settings_dir) if settings_dir is not None else tmp_path / "settings"
    if seed:
        core.settings.update_settings(settings_dir, **seed)
    executor = executor if executor is not None else Immediate()
    store = store if store is not None else FakeStore()
    hub = hub if hub is not None else FakeHub()
    fetcher = fetcher if fetcher is not None else FakeFetcher()
    installer = installer if installer is not None else FakeInstaller()
    env = {"PYANNOTE_CACHE": str(tmp_path / "pc")} if env is None else dict(env)
    browser = Browser()
    probes = Probes(gtx() if gpu == "gtx" else gpu, cores, ram)
    fake_clock = FakeClock(clock)
    audio_seams = {} if audio is None else dict(
        list_devices=audio.list_devices, make_source=audio.make_source, clock=fake_clock)
    deps = WizardDeps(open_url=open_url or browser, submit=executor.submit, env=env,
                      probe_gpu=probes.probe_gpu, cpu_count=probes.cpu_count,
                      probe_ram_mb=probes.probe_ram_mb, store=store, hub=hub, fetcher=fetcher,
                      installer=installer, **audio_seams)
    listening = {} if on_error is None else {"on_error": on_error}
    vm = WizardViewModel(settings_dir, tmp_path / "Data", deps, mode, step=step, **listening)
    return SimpleNamespace(vm=vm, store=store, hub=hub, fetcher=fetcher, installer=installer,
                           executor=executor, browser=browser, probes=probes, env=env,
                           settings_dir=settings_dir, audio=audio, clock=fake_clock)


def settle(vm, limit=8):
    """Tick an Immediate-executor view-model until no job is running; returns the last state."""
    state = vm.tick()
    for _ in range(limit):
        if not state.busy:
            return state
        state = vm.tick()
    raise AssertionError("the view-model stayed busy")
