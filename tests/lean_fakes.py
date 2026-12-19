"""Seams shared by the lean-sessions screen tests: held and immediate futures, fake sizes, and rigs for the two dialogs."""
from pathlib import Path

from process_vm_fakes import Harness

MIB = 1048576
SESSION = "2026-12-14_2031"


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


class HeldFuture:
    """The job runs when it is submitted, but `done()` stays False until `release()`."""

    def __init__(self, fn, released=False):
        self.released = released
        self.error = None
        self.value = None
        try:
            self.value = fn()
        except Exception as caught:
            self.error = caught

    def release(self):
        self.released = True

    def done(self):
        return self.released

    def result(self):
        if not self.released:
            raise RuntimeError("result() asked of a job that has not finished")
        if self.error is not None:
            raise self.error
        return self.value


class HeldSubmit:
    def __init__(self):
        self.futures = []

    def __call__(self, fn):
        self.futures.append(HeldFuture(fn))
        return self.futures[-1]

    def pending(self):
        return [f for f in self.futures if not f.released]

    def release_all(self):
        for future in self.pending():
            future.release()


def immediate(fn):
    return HeldFuture(fn, released=True)


def settle(vm, submit, limit=12):
    """Release every job the view-model has started, tick, and repeat until it stops starting new ones."""
    state = vm.tick()
    for _ in range(limit):
        if not submit.pending():
            break
        submit.release_all()
        state = vm.tick()
    else:
        raise AssertionError("the view-model keeps starting jobs")
    for _ in range(2):
        state = vm.tick()
    return state


class FakeSizes:
    """The `sizes=` seam of the process view-model: records requests and polls, answers from a table."""

    def __init__(self, sizes=None, text=""):
        self.sizes = dict(sizes or {})
        self.text = text
        self.requests = []
        self.polls = 0

    def request(self, campaign_dir, session_paths):
        self.requests.append((Path(campaign_dir), [Path(p) for p in session_paths]))

    def poll(self):
        self.polls += 1

    def size_of(self, path):
        return self.sizes.get(Path(path).name)

    def campaign_text(self):
        return self.text


class LeanHarness(Harness):
    """The process harness with the three storage seams wired in; `sizes=False` and the like leave one out."""

    def __init__(self, tmp_path, *, sizes=True, reclaim=True, share=True, **kw):
        from app.process_vm import ProcessViewModel
        super().__init__(tmp_path, **kw)
        self.sizes = FakeSizes() if sizes is True else (sizes or None)
        self.reclaim_calls = []
        self.share_calls = []
        self.reclaim_result = object()
        self.share_result = object()
        extra = {}
        if self.sizes is not None:
            extra["sizes"] = self.sizes
        if reclaim:
            extra["make_reclaim"] = self.make_reclaim
        if share:
            extra["make_share"] = self.make_share
        self.vm = ProcessViewModel(self.settings_dir, self.make_runner, lambda: self.dir,
                                   lambda: self.recording, **extra)

    def make_reclaim(self, session_dir, on_done):
        self.reclaim_calls.append((session_dir, on_done))
        return self.reclaim_result

    def make_share(self, session_dir):
        self.share_calls.append((session_dir,))
        return self.share_result


class ReclaimRig:
    """A Free up space view-model over fake core calls.

    `current` is what `read_state` and `measure` report: (state, StorageSize) or an exception for `read_state`.
    The first `reclaim` call switches it to `after` (when given) and then returns or raises `outcome`.
    """

    def __init__(self, *, state="chunks", chunks=0, merged=0, other=0, after=None, outcome=4096,
                 submit=None, measure_error=None):
        from core.session_storage import StorageSize
        self.session = Path("Camp") / "sessions" / SESSION
        self.submit = HeldSubmit() if submit is None else submit
        self.current = (state, StorageSize(chunks, merged, other))
        self.after = after
        self.outcome = outcome
        self.measure_error = measure_error
        self.reclaims = []
        self.measures = 0
        self.done = []

    def read_state(self, session):
        if isinstance(self.current, Exception):
            raise self.current
        return {}, self.current[0]

    def measure(self, session):
        self.measures += 1
        if self.measure_error is not None:
            raise self.measure_error
        return self.current[1]

    def reclaim(self, session, mode):
        self.reclaims.append((session, mode))
        if self.after is not None:
            self.current = self.after
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    def vm(self):
        from app.reclaim_vm import ReclaimViewModel
        return ReclaimViewModel(self.session, submit=self.submit, on_done=self.done.append,
                                reclaim=self.reclaim, measure=self.measure, read_state=self.read_state)

    def loaded(self):
        vm = self.vm()
        return vm, settle(vm, self.submit)


class ShareRig:
    """A Share view-model over fake core calls; `create` makes the fake build write a 5000-byte zip."""

    def __init__(self, tmp_path, *, state="chunks", chunks=0, merged=0, other=0, read_error=None,
                 build_error=None, create=True, submit=None):
        from core.session_storage import StorageSize
        self.session = Path(tmp_path) / "Camp" / "sessions" / SESSION
        self.default_dir = Path(tmp_path) / "Documents"
        self.out_dir = Path(tmp_path) / "out"
        self.out_dir.mkdir()
        self.submit = HeldSubmit() if submit is None else submit
        self.state = state
        self.size = StorageSize(chunks, merged, other)
        self.read_error = read_error
        self.build_error = build_error
        self.create = create
        self.builds = []

    def read_state(self, session):
        if self.read_error is not None:
            raise self.read_error
        return {}, self.state

    def measure(self, session):
        return self.size

    def build(self, session, out_path, include_audio=False):
        self.builds.append((session, Path(out_path), include_audio))
        if self.build_error is not None:
            raise self.build_error
        if self.create:
            Path(out_path).write_bytes(b"z" * 5000)
        return ()

    def vm(self):
        from app.share_vm import ShareViewModel
        return ShareViewModel(self.session, submit=self.submit, default_dir=self.default_dir,
                              build=self.build, measure=self.measure, read_state=self.read_state)

    def loaded(self):
        vm = self.vm()
        return vm, settle(vm, self.submit)
