"""The Local AI dialog's view-model: what this PC can run, and the download of the chosen model; no Qt."""
import threading
from dataclasses import dataclass, replace

from app.child_log import failure_trace
from app.messages import MESSAGES
from app.storage_sizes import format_size
from app.wizard_jobs import facts
from core.ai_download import fetch_local_ai
from core.ai_files import PINNED, download_counts, held_bytes, ready_paths, space_needed
from core.hardware import local_ai_plan
from core.update_check import UpdateError
from core.update_install import UpdateCancelled

BUSY = ("checking", "working")


@dataclass(frozen=True)
class LocalAiState:
    """`kind` is checking, unsupported, offer, working, failed or ready.

    `progress` is 0..1, or None while unpacking. `options` lists the kinds offered, `selected` is one of them.
    `downloading` names the model being fetched, on working states only.
    """
    kind: str
    message: str = ""
    progress: float = None
    sizes: str = ""
    about: str = ""
    options: tuple = ()
    selected: str = None
    can_get_other: bool = False
    downloading: str = ""


@dataclass(frozen=True)
class _Found:
    """What the disk holds for one option, read on the worker so the UI thread never has to."""
    option: object
    ready: bool
    counts: tuple
    needed: int
    started: bool


class LocalAiViewModel:
    """The wizard's `facts` reads `probe_gpu`, `cpu_count` and `probe_ram_mb` from this object."""

    def __init__(self, root, *, client, submit, probe_gpu, cpu_count, probe_ram_mb, free_bytes, platform,
                 on_error, catalogue=PINNED):
        self._root = root
        self._client = client
        self._submit = submit
        self.probe_gpu = probe_gpu
        self.cpu_count = cpu_count
        self.probe_ram_mb = probe_ram_mb
        self._free_bytes = free_bytes
        self._platform = platform
        self._on_error = on_error
        self._catalogue = catalogue
        self._lock = threading.Lock()
        self._state = None
        self._cancel = threading.Event()
        self._report = None
        self._plan = None
        self._found = {}
        self._free = None
        self._option = None

    def available(self):
        """The pinned engine builds are Windows programs."""
        return self._platform == "win32"

    def state(self):
        with self._lock:
            report, self._report = self._report, None
            state = self._state
        if report is not None:
            self._on_error("local_ai", report[0], trace=report[1])
        return state

    def open(self, idle):
        """Start the hardware check; True when one started."""
        if not (self.available() and idle and self._state is None):
            return False
        self._start_check()
        return True

    def choose(self, kind):
        with self._lock:
            state = self._state
            if state is not None and state.kind == "offer" and kind in state.options:
                self._state = self._offer(state.options, kind)

    def other_model(self):
        with self._lock:
            state = self._state
            if state is not None and state.kind == "ready" and state.can_get_other:
                self._state = self._offer_missing()

    def download(self):
        state = self._state
        if state is not None and state.kind == "offer":
            self._start_download(self._found[state.selected].option)

    def try_again(self):
        if self._state is None or self._state.kind != "failed":
            return
        if self._option is None:
            self._start_check()
        else:
            self._start_download(self._option)

    def cancel(self):
        """Stop the check or download at once for the user; True when there was one."""
        with self._lock:
            if self._state is None or self._state.kind not in BUSY:
                return False
            self._cancel.set()
            self._state = None
            return True

    def dismiss(self):
        with self._lock:
            if self._state is not None and self._state.kind not in BUSY:
                self._state = None

    def _start(self, state, job):
        """Show `state` and run `job(attempt)`; each attempt has its own cancel flag."""
        attempt = threading.Event()
        with self._lock:
            self._cancel = attempt
            self._state = state
        self._submit(lambda: self._run(job, attempt))

    def _run(self, job, attempt):
        try:
            job(attempt)
        except UpdateCancelled:
            return
        except UpdateError as error:
            self._fail(attempt, f"local_ai_{error.kind}", error)
        except Exception as error:  # an unexpected failure must end in a message, never a bar that runs for ever
            self._fail(attempt, "local_ai_failed", error)

    def _publish(self, attempt, state, report=None):
        with self._lock:
            if attempt is self._cancel and not attempt.is_set():
                self._state = state
                self._report = report or self._report

    def _fail(self, attempt, key, error):
        fields = {}
        if self._option is not None:
            found = self._look(self._option)
            self._found[self._option.kind] = found
            if key == "local_ai_space":
                fields = {"needed": format_size(found.needed), "free": format_size(self._read_free() or 0)}
        self._publish(attempt, LocalAiState("failed", MESSAGES[key].format(**fields)), (key, failure_trace(error)))

    def _start_check(self):
        self._option = None
        self._start(LocalAiState("checking", MESSAGES["local_ai_checking"]), self._check)

    def _check(self, attempt):
        hardware, _ = facts(self, tolerate_gpu_failure=True)
        plan = local_ai_plan(hardware)
        if plan.recommended == "handoff":
            message = MESSAGES[plan.text_key].format(**plan.text_params)
            self._publish(attempt, LocalAiState("unsupported", message))
            return
        self._survey(attempt, plan)

    def _start_download(self, option):
        self._option = option
        held, total = self._found[option.kind].counts
        self._start(self._downloading(option, held, total), lambda attempt: self._fetch(attempt, option))

    def _fetch(self, attempt, option):
        def progress(stage, received, total):
            if stage == "unpacking":
                self._publish(attempt, self._working(option, MESSAGES["local_ai_unpacking"]))
            else:
                self._publish(attempt, self._downloading(option, received, total))

        fetch_local_ai(self._root, option, self._client, progress, attempt.is_set, self._free_bytes,
                       catalogue=self._catalogue)
        self._survey(attempt, self._plan)

    def _downloading(self, option, received, total):
        message = MESSAGES["local_ai_progress"].format(received=format_size(received), total=format_size(total))
        return self._working(option, message, received / total if total else 0.0)

    @staticmethod
    def _working(option, message, progress=None):
        model = MESSAGES[f"ai_model_{option.model_class}"]
        return LocalAiState("working", message, progress,
                            downloading=MESSAGES["local_ai_downloading"].format(model=model))

    def _look(self, option):
        item = self._catalogue.models[option.model_class]
        return _Found(option, ready_paths(self._root, option, self._catalogue) is not None,
                      download_counts(self._root, option, self._catalogue),
                      space_needed(self._root, option, self._catalogue), held_bytes(self._root, item) > 0)

    def _read_free(self):
        try:
            return self._free_bytes(self._root)
        except OSError:
            return None

    def _survey(self, attempt, plan):
        """Read the disk for every local option, then show what is ready or offer what is not."""
        found = {option.kind: self._look(option) for option in plan.options if option.model_class}
        free = self._read_free()
        with self._lock:
            if attempt is not self._cancel or attempt.is_set():
                return
            self._plan, self._found, self._free = plan, found, free
            ready = [item.option for item in found.values() if item.ready]
            if not ready:
                self._state = self._offer_missing()
                return
            models = " and ".join(MESSAGES[f"ai_model_{option.model_class}"] for option in ready)
            self._state = LocalAiState("ready", MESSAGES["local_ai_ready"].format(models=models),
                                       can_get_other=len(ready) < len(found))

    def _offer_missing(self):
        """Offer what is not downloaded, selecting the recommended model unless only the other was started."""
        kinds = tuple(kind for kind, item in self._found.items() if not item.ready)
        started = [kind for kind in kinds if self._found[kind].started]
        recommended = self._plan.recommended if self._plan.recommended in kinds else kinds[0]
        selected = started[0] if started and recommended not in started else recommended
        return self._offer(kinds, selected)

    def _offer(self, kinds, selected):
        found = self._found[selected]
        held, total = found.counts
        sizes = {"download": format_size(total - held), "needed": format_size(found.needed)}
        key = "local_ai_sizes_unknown"
        if self._free is not None:
            key, sizes["free"] = "local_ai_sizes", format_size(self._free)
        about = MESSAGES["local_ai_about"].format(model=MESSAGES[f"ai_model_{found.option.model_class}"])
        offer = LocalAiState("offer", MESSAGES[self._plan.text_key].format(**self._plan.text_params))
        return replace(offer, sizes=MESSAGES[key].format(**sizes), about=about, options=kinds, selected=selected)
