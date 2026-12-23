"""Fakes for the processing child: an app folder, a campaign, scripted engines and the stdin pipe."""
import copy
import io
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from core.hardware import GpuInfo
from processing_fakes import MANIFEST, FakeEngines, Rig, dump, seg
from wizard_fakes import SERVICE_USER, FakeStore

PARTY = '[party]\n"Zed" = "Z"\n"Ann" = "Elf"\n[final]\nnum_table_speakers = 4\n'
APP_PROMPT = "APP PROMPT\n\nBe brief.\n\n"
ZOE = "table/Zoë.flac"
TERMINAL = ("done", "cancelled", "error")


GTX1060 = GpuInfo("GTX 1060", (6, 1), 6144)
GTX1660 = GpuInfo("GTX 1660", (7, 5), 6144)


def make_app_dir(root, config_token=""):
    app = Path(root)
    app.mkdir(parents=True, exist_ok=True)
    (app / "config.toml").write_text(
        '[session]\nmy_name = "Anthony"\n\n[party]\n"Anthony" = "DM"\n"Decoy" = "Nobody"\n\n'
        '[final]\nmodel = "m-cfg"\ndevice = "cpu"\ncompute_type = "float32"\nlanguage = "en"\n'
        f'beam_size = 5\ninitial_prompt = "Config names"\nnum_table_speakers = 3\n'
        f'hf_token = "{config_token}"\nmatch_threshold = 0.55\n', encoding="utf-8")
    (app / "summary_prompt.md").write_text(APP_PROMPT, encoding="utf-8")
    (app / "campaign_notes.md").write_text("DECOY NOTES", encoding="utf-8")
    dump(app / "voiceprints.json", {"Decoy": {"embedding": [3, 4, 0], "count": 1}})
    return app


class ZoeEngines(FakeEngines):
    """The shared fake engines plus an unreadable `table/Zoë.flac` and a noisy `diarize`."""

    def __init__(self, log, **kwargs):
        super().__init__(log, **kwargs)
        self.stdout_was_stderr = None

    def read_audio(self, path):
        path = Path(path)
        if f"{path.parent.name}/{path.name}" == ZOE:
            self.log.append(("read", path))
            raise OSError("bad header")
        return super().read_audio(path)

    def diarize(self, audio, **kwargs):
        self.stdout_was_stderr = sys.stdout is sys.stderr
        print("noise")
        return super().diarize(audio, **kwargs)


class Segments:
    """Mic segments that arrive 10 ms apart; `after_first` runs once, right after the first one."""

    def __init__(self, count, after_first=None, delay=0.01):
        self.count, self.after_first, self.delay = count, after_first, delay

    def __iter__(self):
        for i in range(self.count):
            yield seg(i * 0.01, i * 0.01 + 0.005, f"word{i}")
            if i == 0 and self.after_first is not None:
                self.after_first()
            time.sleep(self.delay)


class StdinPipe:
    """A real pipe: the child reads `stdin`, the test writes lines or closes the write end."""

    def __init__(self):
        read_fd, self._write_fd = os.pipe()
        self.stdin = os.fdopen(read_fd, "r", encoding="utf-8")
        self._open = True

    def write(self, text):
        os.write(self._write_fd, text.encode("utf-8"))

    def close_write(self):
        if self._open:
            self._open = False
            os.close(self._write_fd)


class FakeClock:
    """A monotonic clock that only moves when a test (or a billed fake engine) advances it."""

    def __init__(self, start=5000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class Billed:
    """Segments that move the clock by `seconds` when the transcription starts pulling them."""

    def __init__(self, segments, clock, seconds):
        self.segments, self.clock, self.seconds = segments, clock, seconds

    def __iter__(self):
        self.clock.advance(self.seconds)
        yield from self.segments


def make_deps(app_dir, store, stdin, stdout, make_engines, *, gpu=None, cores=8, environ=None, clock=None):
    def probe_gpu():
        if isinstance(gpu, BaseException):
            raise gpu
        return gpu
    return SimpleNamespace(stdin=stdin, stdout=stdout, app_dir=Path(app_dir), store=store,
                           probe_gpu=probe_gpu, cpu_count=lambda: cores, probe_ram_mb=lambda: None,
                           make_engines=make_engines, environ={} if environ is None else environ,
                           clock=FakeClock() if clock is None else clock)


class Job:
    """A campaign `<tmp>/Data/Camp` with one session, an app folder and the child's seams."""

    def __init__(self, tmp_path, *, token="hf_store", config_token="", environ=None, gpu=None,
                 cores=8, store_fail=(), campaign_file=PARTY + 'initial_prompt = "Names: Zoë"\n'):
        self.tmp = Path(tmp_path)
        self.gpu, self.cores = gpu, cores
        self.campaign = self.tmp / "Data" / "Camp"
        self.rig = Rig(self.campaign)
        self.rig.engines = ZoeEngines(self.rig.log)
        manifest = copy.deepcopy(MANIFEST)
        manifest["chunks"]["table"][1]["file"] = ZOE
        dump(self.rig.session_dir / "manifest.json", manifest)
        if campaign_file is not None:
            (self.campaign / "campaign.toml").write_text(campaign_file, encoding="utf-8")
        dump(self.rig.voiceprints, {"Bryn": {"embedding": [3, 4, 0], "count": 1}})
        self.rig.notes.write_text("CAMP NOTES", encoding="utf-8")
        self.rig.prompt.unlink()
        self.app_dir = make_app_dir(self.tmp / "app", config_token)
        self.settings_dir = self.tmp / "settings"
        self.store = FakeStore({SERVICE_USER: token} if token else None, fail=store_fail)
        self.pipe = StdinPipe()
        self.out = io.StringIO()
        self.clock = FakeClock()
        self.deps = make_deps(self.app_dir, self.store, self.pipe.stdin, self.out,
                              lambda: self.rig.engines, gpu=gpu, cores=cores, environ=environ,
                              clock=self.clock)
        self.session_dir = self.rig.session_dir

    def argv(self):
        return [str(self.session_dir), str(self.settings_dir)]

    def charge(self, *, load_whisper=0.0, mic=0.0, game=0.0, diarize=0.0):
        """Makes each fake engine call move the job's clock by the given seconds, as a slow real one would."""
        engines, clock = self.rig.engines, self.clock
        load, slow_diarize = engines.load_whisper, engines.diarize

        def charged_load(*args, **kwargs):
            clock.advance(load_whisper)
            return load(*args, **kwargs)

        def charged_diarize(*args, **kwargs):
            clock.advance(diarize)
            return slow_diarize(*args, **kwargs)
        engines.load_whisper, engines.diarize = charged_load, charged_diarize
        engines.mic_segments = Billed(engines.mic_segments, clock, mic)
        engines.game_segments = Billed(engines.game_segments, clock, game)

    def expected_key(self, model=None):
        """The history key a run of this job should use, built through the hardware and settings code the run reads."""
        from core.hardware import HardwareFacts, assess, effective_tiers, model_for
        from core.run_history import device_key
        from core.settings import load_settings
        facts = HardwareFacts(self.gpu, self.cores, 0)
        assessment = assess(facts)
        if model is None:
            model = model_for("final", effective_tiers(load_settings(self.settings_dir), assessment)[1])
        return device_key(facts, assessment, model)

    @property
    def history_path(self):
        return self.tmp / "Data" / "processing_times.json"

    def run(self, argv=None):
        from app.process_job import main
        return main(self.argv() if argv is None else argv, self.deps)

    def raw_events(self):
        return [json.loads(line) for line in self.out.getvalue().splitlines()]

    def events(self):
        """The protocol lines without an error line's `trace`, whose line numbers no test should pin."""
        return [{k: v for k, v in event.items() if k != "trace"} for event in self.raw_events()]

    def close(self):
        self.pipe.close_write()


def terminal_events(events):
    return [e for e in events if e["type"] in TERMINAL]


def without_voices(events):
    return [e for e in events if e["type"] != "voices"]


def step_line(step_id):
    return {"type": "step", "step": step_id}


def full_run_events(skipped_file):
    def stage(name, status):
        return {"type": "stage", "stage": name, "status": status}

    def progress(name, done, total):
        return {"type": "progress", "stage": name, "done": done, "total": total}
    return [{"type": "estimate", "stages": {}},
            stage("mic", "started"), step_line("load_speech_model"), step_line("read_mic_audio"),
            step_line("transcribe_mic"), progress("mic", 2.0, 10.0), progress("mic", 8.0, 10.0),
            progress("mic", 1, 1), stage("mic", "done"),
            stage("game", "started"), step_line("read_game_audio"), {"type": "skipped", "file": skipped_file},
            step_line("transcribe_game"),
            progress("game", 2.0, 50.0), progress("game", 22.0, 50.0), progress("game", 30.0, 50.0),
            progress("game", 1, 1), stage("game", "done"),
            stage("speakers", "started"), step_line("find_speakers"), stage("speakers", "done"),
            stage("render", "started"), step_line("write_transcript"), stage("render", "done"),
            {"type": "done"}]
