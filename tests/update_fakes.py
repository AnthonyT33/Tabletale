"""Fakes for the update slice: a GitHub release payload, a fake HTTP client, an installed app folder, a recording launch and a fake dialog view-model."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

VERSION = "0.2.0"
CURRENT = "0.1.0"
BODY = "## Fixes\r\n- Import reads <b>x</b> files\r\n- caf\u00e9 notes\r\n"
VERSION_INPUTS = ["1.2.3", "0.0.0", "10.20.30", "01.2.3", "1.02.3", "1.2", "1.2.3.4", "1.2.3rc1", " 1.2.3",
                  "1.2.3 ", "1.2.3\n", "v1.2.3", "", "1.2.x", "-1.2.3", "1,2,3"]
CHUNK = 524288
PARTS = (b"a" * CHUNK, b"b" * CHUNK, b"c" * CHUNK)
INSTALLER = b"".join(PARTS)
SIZE = len(INSTALLER)
REPO_URL = "https://github.com/AnthonyT33/DnD-Transcriber/releases/download"


def installer_file(version=VERSION):
    return "Tabletale-Setup-" + version + ".exe"


def checksum_file(version=VERSION):
    return installer_file(version) + ".sha256"


def installer_url(version=VERSION):
    return f"{REPO_URL}/v{version}/{installer_file(version)}"


def checksum_url(version=VERSION):
    return f"{REPO_URL}/v{version}/{checksum_file(version)}"


def checksum_line(data=INSTALLER, version=VERSION):
    return (hashlib.sha256(data).hexdigest() + "  " + installer_file(version) + "\n").encode("ascii")


def api_release(version=VERSION, body=BODY, size=SIZE):
    """A GitHub 'latest release' answer with both assets, the shape check_for_update parses."""
    return {
        "tag_name": f"v{version}", "name": f"Tabletale {version}", "draft": False, "prerelease": False,
        "body": body, "html_url": f"https://github.com/AnthonyT33/DnD-Transcriber/releases/tag/v{version}",
        "assets": [
            {"name": installer_file(version), "size": size, "browser_download_url": installer_url(version)},
            {"name": checksum_file(version), "size": 97, "browser_download_url": checksum_url(version)},
        ],
    }


def make_release(version=VERSION, notes=BODY, size=SIZE, url=None):
    from core.update_check import Release
    return Release(version=version, notes=notes, installer_url=url or installer_url(version),
                   checksum_url=checksum_url(version), size=size)


def installed_app(root, version=CURRENT):
    """An app folder laid out as installed: python/pythonw.exe plus a pyproject.toml carrying `version`."""
    app_dir = Path(root) / "app_dir"
    (app_dir / "python").mkdir(parents=True)
    (app_dir / "python" / "pythonw.exe").write_bytes(b"MZ")
    set_app_version(app_dir, version)
    return app_dir


def set_app_version(app_dir, version):
    (Path(app_dir) / "pyproject.toml").write_text(
        f'[project]\nname = "tabletale"\nversion = "{version}"\nrequires-python = ">=3.11"\n', encoding="utf-8")


def write_pending(settings_dir, **fields):
    data = {"version": VERSION, "from_version": CURRENT, "notes": BODY, **fields}
    Path(settings_dir).mkdir(parents=True, exist_ok=True)
    path = Path(settings_dir) / "pending_update.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def pending_path(settings_dir):
    return Path(settings_dir) / "pending_update.json"


def read_pending(settings_dir):
    return json.loads(pending_path(settings_dir).read_text(encoding="utf-8"))


class FakeClient:
    """The update HTTP client protocol: get_json(url), get_bytes(url, limit), stream(url) -> (chunks, total).

    `calls` logs every request. `before_chunk(n)` runs just before chunk n is handed over; `after_chunk(n)` runs
    each time the consumer comes back for more after chunk n.
    `stream_error` is (n, exception): raised once chunk n has been handed over.
    """

    def __init__(self, release=None, *, parts=PARTS, checksum=None, total="size", json_error=None,
                 bytes_error=None, stream_error=None, before_chunk=None, after_chunk=None,
                 release_version=VERSION):
        self.release = api_release(release_version) if release is None else release
        self.parts = parts
        self.checksum = checksum_line(b"".join(parts), release_version) if checksum is None else checksum
        self.total = sum(len(p) for p in parts) if total == "size" else total
        self.json_error = json_error
        self.bytes_error = bytes_error
        self.stream_error = stream_error
        self.before_chunk = before_chunk
        self.after_chunk = after_chunk
        self.calls = []

    def get_json(self, url):
        self.calls.append(("get_json", url))
        if self.json_error is not None:
            raise self.json_error
        return copy.deepcopy(self.release)

    def get_bytes(self, url, limit):
        self.calls.append(("get_bytes", url, limit))
        if self.bytes_error is not None:
            raise self.bytes_error
        return self.checksum

    def stream(self, url):
        self.calls.append(("stream", url))
        return self._chunks(), self.total

    def _chunks(self):
        for number, part in enumerate(self.parts, start=1):
            if self.before_chunk is not None:
                self.before_chunk(number)
            yield part
            if self.after_chunk is not None:
                self.after_chunk(number)
            if self.stream_error is not None and self.stream_error[0] == number:
                raise self.stream_error[1]

    def kinds(self):
        return [call[0] for call in self.calls]


class RecordingLaunch:
    """The launch seam: records argv lists, optionally checks the world first or raises."""

    def __init__(self, error=None, before=None):
        self.calls = []
        self.error = error
        self.before = before

    def __call__(self, argv):
        if self.before is not None:
            self.before(argv)
        self.calls.append(list(argv))
        if self.error is not None:
            raise self.error


class FakeClock:
    def __init__(self, now=0.0):
        self.now = now

    def __call__(self):
        return self.now


class UpdateRig:
    """An UpdateViewModel over tmp folders: installed app at CURRENT, a FakeClient, a hand-completed submit, a recording launch."""

    def __init__(self, tmp_path, *, client=None, platform="win32", app_version=CURRENT, release_version=VERSION,
                 launch=None, submit=None, pending=None):
        from import_start_fakes import ManualSubmit
        self.root = Path(tmp_path)
        self.settings_dir = self.root / "settings"
        self.download_dir = self.root / "temp" / "Tabletale-update"
        self.app_dir = installed_app(self.root, app_version)
        self.client = client if client is not None else FakeClient(release_version=release_version)
        self.platform = platform
        self.submit = submit if submit is not None else ManualSubmit()
        self.launch = launch if launch is not None else RecordingLaunch()
        if pending is not None:
            write_pending(self.settings_dir, **pending)
        self.vm = self.build()

    def build(self):
        from app.update_vm import UpdateViewModel
        return UpdateViewModel(settings_dir=self.settings_dir, app_dir=self.app_dir, client=self.client,
                               submit=self.submit, download_dir=self.download_dir, launch=self.launch,
                               platform=self.platform)

    def fresh(self, client=None):
        """A new view-model over the same folders: what the next start of the app sees."""
        from import_start_fakes import ManualSubmit
        if client is not None:
            self.client = client
        self.submit = ManualSubmit()
        self.vm = self.build()
        return self.vm

    def checked(self, idle=True):
        """start(), finish the background check, then the item now due (or None)."""
        self.vm.start()
        self.submit.complete(0)
        return self.vm.tick(idle)

    def offered(self):
        state = self.checked()
        assert state is not None and state.kind == "offer"
        return state

    def message(self):
        return getattr(self.vm.state(), "message", None)


def raising_submit():
    """A submit whose futures finish with an error, standing in for a check job that died."""
    from import_start_fakes import ManualFuture, ManualSubmit

    def boom():
        raise RuntimeError("the check job died")

    class RaisingSubmit(ManualSubmit):
        def __call__(self, fn):
            future = ManualFuture(boom)
            self.calls.append(future)
            return future

    return RaisingSubmit()


def fake_state(kind="offer", *, version=VERSION, current=CURRENT, notes=BODY, progress=None, message="",
               close_app=False):
    return SimpleNamespace(kind=kind, version=version, current=current, notes=notes, progress=progress,
                           message=message, close_app=close_app)


class FakeDialogVm:
    """What UpdateDialog and the window need of a view-model; `calls` records only the user's answers."""

    def __init__(self, state=None):
        self.current = state if state is not None else fake_state()
        self.calls = []
        self.tick_idle = []
        self.due = []
        self.cancel_result = True
        self.on_cancel = None
        self.checks = []
        self.switches = []
        self.is_available = True
        self.startup_on = True
        self.switch_problem = None
        self.check_result = True

    def state(self):
        return self.current

    def answer(self, choice):
        self.calls.append(("answer", choice))

    def cancel(self):
        self.calls.append(("cancel",))
        if self.on_cancel is not None:
            self.on_cancel()
        return self.cancel_result

    def available(self):
        return self.is_available

    def startup_check_on(self):
        return self.startup_on

    def set_startup_check(self, on):
        self.switches.append(on)
        # fails once only, so a view that saves again while restoring its tick cannot loop forever
        problem, self.switch_problem = self.switch_problem, None
        if problem is None:
            self.startup_on = on
        return problem

    def check_now(self, idle):
        self.checks.append(idle)
        if self.check_result:
            self.current = fake_state("checking", version="", notes="")
        return self.check_result

    def dismiss(self):
        self.calls.append(("dismiss",))

    def start(self):
        pass

    def tick(self, idle):
        self.tick_idle.append(idle)
        return self.due.pop(0) if self.due else None
