"""Fakes for the import slice: a scripted decoder, a chunk-recording encoder and a scripted import runner."""
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from process_vm_fakes import Harness

SR = 16000
E = 1700000000.5
NAME = "Night one"
BASE_TIME = datetime(2026, 12, 14, 20, 30)
NAME_AT_100 = "2026-12-14_2031"


def local_time(epoch):
    return BASE_TIME + timedelta(seconds=epoch)


def tree_state(root):
    """Every path under `root` (folders too) with its bytes, so a leftover empty folder shows up."""
    root = Path(root)
    return {p.relative_to(root).as_posix(): (p.read_bytes() if p.is_file() else None)
            for p in sorted(root.rglob("*"))}


def seed_other_session(campaign):
    from session_tree import add_session
    return add_session(campaign, "S", 5, ended=True, files=["for_ai.md"])


class FakeFile:
    """One scripted audio file: `data` served in `block`-sample pieces, then optionally a failure."""

    def __init__(self, data, *, block, duration, fail_after=None, error=None, fail_on_open=False):
        self.data = np.asarray(data, np.float32)
        self.block = block
        self.duration = duration
        self.fail_after = fail_after
        self.error = error
        self.fail_on_open = fail_on_open


def constant(value, samples, block, duration="auto", **kwargs):
    return FakeFile(np.full(samples, value, np.float32), block=block,
                    duration=samples / SR if duration == "auto" else duration, **kwargs)


def f1(**kwargs):
    return constant(0.25, 40000, 7000, **kwargs)


def f2(**kwargs):
    return constant(-0.5, 19200, 5000, **kwargs)


class FakeDecoder:
    def __init__(self, files):
        self.files = {str(path): spec for path, spec in files.items()}
        self.yielded = 0
        self.before_block = None

    def duration(self, path):
        return self.files[str(path)].duration

    def blocks(self, path):
        from core.importer import DecodeError
        spec = self.files[str(path)]
        if spec.fail_on_open:
            raise DecodeError("cannot open")
        return self._iterate(spec, DecodeError)

    def _iterate(self, spec, decode_error):
        for index, start in enumerate(range(0, len(spec.data), spec.block)):
            if spec.fail_after is not None and index >= spec.fail_after:
                raise spec.error if spec.error is not None else decode_error("corrupt")
            if self.before_block is not None:
                self.before_block(self.yielded)
            piece = spec.data[start:start + spec.block]
            self.yielded += len(piece)
            yield piece


class ChunkEncoder:
    """Stands in for FlacEncoder: records every array it is asked to write; `fail_on` is a 0-based write count."""

    def __init__(self, fail_on=None, error=None):
        self.arrays = []
        self.fail_on = fail_on
        self.error = error

    def write(self, f, audio16k):
        if self.fail_on is not None and len(self.arrays) == self.fail_on:
            raise self.error
        f.write(b"fake-flac")
        self.arrays.append(np.array(audio16k))


def import_two(tmp_path, decoder=None, encoder=None, *, name=NAME, start_epoch=E, **kwargs):
    """Imports F1 then F2 into `<tmp>/Camp`; returns (campaign, files, decoder, encoder, result)."""
    from core.importer import import_recording
    campaign = tmp_path / "Camp"
    campaign.mkdir(parents=True, exist_ok=True)
    files = [tmp_path / "f1.wav", tmp_path / "f2.wav"]
    decoder = decoder or FakeDecoder({files[0]: f1(), files[1]: f2()})
    encoder = encoder or ChunkEncoder()
    kwargs.setdefault("chunk_seconds", 1)
    result = import_recording(campaign, files, name=name, start_epoch=start_epoch, decoder=decoder,
                              encoder=encoder, **kwargs)
    return campaign, files, decoder, encoder, result


class ImportRunner:
    def __init__(self, start_error=None):
        self.start_error = start_error
        self.starts = []
        self.log_paths = []
        self.cancels = 0
        self.kills = 0
        self.queued = []
        self.finished = False
        self.code = None

    def exit_code(self):
        return self.code

    def start_args(self, args, log_path=None):
        if self.start_error is not None:
            raise self.start_error
        self.starts.append(list(args))
        self.log_paths.append(log_path)

    def feed(self, *events, finished=False):
        self.queued += events
        self.finished = self.finished or finished

    def poll(self):
        events, self.queued = self.queued, []
        return events, self.finished

    def cancel(self):
        self.cancels += 1

    def kill(self):
        self.kills += 1


def progress(done, total):
    return {"type": "progress", "done": done, "total": total}


def done(folder):
    return {"type": "done", "folder": folder}


CANCELLED = {"type": "cancelled"}


def error(kind, file=None):
    return {"type": "error", "kind": kind, "file": file}


CHOICE = [("a.wav", 300), ("C.wav", 100), ("b.wav", 100)]
JOIN_ORDER = ["b.wav", "C.wav", "a.wav"]


class ImportHarness:
    """An ImportViewModel over a scripted runner; file times come from `self.mtimes`.

    `vm_seams` (duration, submit, clock, epoch_of, or a replacement mtime or local_time) go to the view-model as given.
    """

    def __init__(self, tmp_path, start_error=None, **vm_seams):
        from app.import_vm import ImportViewModel
        self.campaign = Path(tmp_path) / "Camp"
        self.campaign.mkdir(parents=True, exist_ok=True)
        self.audio = Path(tmp_path) / "audio"
        self.mtimes = {}
        self.runners = []
        self.imported = []
        self.start_error = start_error
        self.now = 0.0
        seams = {"mtime": self.mtime, "local_time": local_time, **vm_seams}
        self.vm = ImportViewModel(self.campaign, self.make_runner, self.imported.append, **seams)

    def make_runner(self):
        self.runners.append(ImportRunner(self.start_error))
        return self.runners[-1]

    @property
    def runner(self):
        return self.runners[-1]

    def mtime(self, path):
        try:
            return self.mtimes[str(path)]
        except KeyError:
            raise FileNotFoundError(str(path)) from None

    def path(self, name):
        return str(self.audio / name)

    def choose(self, *entries, state=False):
        for name, when in entries:
            if when is not None:
                self.mtimes[self.path(name)] = when
        self.vm.choose_files([self.path(name) for name, _ in entries])
        return self.tick() if state else None

    def tick(self):
        self.now += 1.0
        return self.vm.tick(self.now)

    def start_chosen(self):
        self.choose(*CHOICE)
        self.vm.start()
        return self.tick()

    def finish(self, *events):
        self.runner.feed(*events, finished=True)
        return self.tick()


class FakeStdout:
    def __init__(self):
        import queue
        self.lines = queue.Queue()

    def feed(self, *lines):
        for line in lines:
            self.lines.put(line if isinstance(line, str) else json.dumps(line))

    def eof(self):
        self.lines.put(None)

    def readline(self):
        item = self.lines.get()
        if item is None:
            self.lines.put(None)
            return ""
        return item + "\n"

    def __iter__(self):
        return iter(self.readline, "")

    def close(self):
        pass


class FakeProc:
    def __init__(self):
        import threading
        self.stdout = FakeStdout()
        self.stdin = _Stdin()
        self.returncode = None
        self.exited = threading.Event()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        import subprocess
        if not self.exited.wait(timeout):
            raise subprocess.TimeoutExpired("fake", timeout)
        return self.returncode

    def exit(self, code=0):
        self.returncode = code
        self.exited.set()

    def kill(self):
        pass


class _Stdin:
    def write(self, text):
        return len(text)

    def flush(self):
        pass

    def close(self):
        pass


class FakePopen:
    def __init__(self):
        self.calls = []
        self.proc = None

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        self.proc = FakeProc()
        return self.proc


class JobRig:
    """The import child's seams over a real campaign folder holding one other session `S`."""

    def __init__(self, tmp_path, *, files=None, make_decoder=None, encoder=None):
        import io

        from process_job_fakes import StdinPipe
        self.tmp = Path(tmp_path)
        self.campaign = self.tmp / "Camp"
        self.campaign.mkdir()
        seed_other_session(self.campaign)
        self.files = [str(self.tmp / "f1.m4a"), str(self.tmp / "f2.m4a")]
        self.decoder = FakeDecoder(files or {self.files[0]: constant(0.25, 70 * SR, 100000),
                                             self.files[1]: constant(-0.5, 20 * SR, 100000)})
        self.encoder = encoder if encoder is not None else ChunkEncoder()
        self.pipe = StdinPipe()
        self.out = io.StringIO()
        make_decoder = make_decoder or (lambda *a, **k: self.decoder)
        from types import SimpleNamespace
        self.deps = SimpleNamespace(stdin=self.pipe.stdin, stdout=self.out, make_decoder=make_decoder,
                                    make_encoder=lambda *a, **k: self.encoder)

    def argv(self):
        return [str(self.campaign), NAME, "1700000000.5", *self.files]

    def run(self, argv=None):
        from app.import_job import main
        return main(self.argv() if argv is None else argv, self.deps)

    def raw_events(self):
        return [json.loads(line) for line in self.out.getvalue().splitlines()]

    def events(self):
        """The protocol lines without an error line's `trace`, whose line numbers no test should pin."""
        return [{k: v for k, v in event.items() if k != "trace"} for event in self.raw_events()]

    def close(self):
        self.pipe.close_write()


class ImportProcessHarness(Harness):
    """The Process tab's Harness with an import maker wired in; `import_calls` records each maker call."""

    def __init__(self, tmp_path, **kwargs):
        super().__init__(tmp_path, **kwargs)
        from app.process_vm import ProcessViewModel
        self.import_calls = []
        self.import_result = object()
        self.vm = ProcessViewModel(self.settings_dir, self.make_runner, lambda: self.dir,
                                   lambda: self.recording, make_import=self.make_import)

    def make_import(self, campaign_dir, on_imported=None):
        self.import_calls.append((campaign_dir, on_imported))
        return self.import_result
