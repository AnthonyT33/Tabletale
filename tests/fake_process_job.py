"""Runs the processing child's `main` with fake engines, for tests that start a real child process.

FAKE_JOB_SLOW=1 makes the mic transcription take about four seconds, so a test can cancel or kill it.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from app.process_job import main  # noqa: E402
from process_job_fakes import GTX1060, Segments, ZoeEngines, make_app_dir, make_deps  # noqa: E402
from wizard_fakes import SERVICE_USER, FakeStore  # noqa: E402


def run():
    engines = ZoeEngines([])
    if os.environ.get("FAKE_JOB_SLOW"):
        engines.mic_segments = Segments(400)
    app_dir = make_app_dir(Path(tempfile.mkdtemp()))
    deps = make_deps(app_dir, FakeStore({SERVICE_USER: "hf_store"}), sys.stdin, sys.stdout,
                     lambda: engines, gpu=GTX1060)
    return main(sys.argv[1:], deps)


if __name__ == "__main__":
    sys.exit(run())
