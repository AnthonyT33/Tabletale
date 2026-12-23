import errno
import json
import time

import pytest
from diagnostics_fakes import (SECRET, TRACE, assert_clean, caught, chaining_helper, context_helper, disk_helper,
                               frame, windows_helper)
from import_fakes import SR, FakeFile, constant
from process_job_fakes import GTX1060, Segments, terminal_events


@pytest.fixture
def job(tmp_path):
    from process_job_fakes import Job
    made = Job(tmp_path, gpu=GTX1060)
    yield made
    made.close()


@pytest.fixture
def rig(tmp_path):
    from import_fakes import JobRig
    made = JobRig(tmp_path)
    yield made
    made.close()


def types_of(trace):
    return [line for line in trace if not line.startswith("  ")]


def test_a_trace_names_each_exception_of_the_cause_chain_with_its_frames_and_nothing_from_its_message():
    from app.child_log import failure_trace

    trace = failure_trace(caught(chaining_helper))

    assert trace == [
        "RuntimeError", frame(caught, 2), frame(chaining_helper, 4),
        "OSError (errno 28)", frame(chaining_helper, 2), frame(disk_helper, 1),
    ]
    assert_clean(trace)
    assert not [line for line in trace if "\\" in line or "/" in line or ".py" in line]


def test_a_trace_follows_an_implicit_context_and_shows_an_integer_winerror_instead_of_errno():
    from app.child_log import failure_trace

    trace = failure_trace(caught(context_helper))

    assert trace == [
        "ValueError", frame(caught, 2), frame(context_helper, 4),
        "diagnostics_fakes.FakeWinError (winerror 1450)", frame(context_helper, 2), frame(windows_helper, 1),
    ]


def test_a_trace_keeps_the_first_four_exceptions_and_the_innermost_eight_frames_of_each():
    from app.child_log import failure_trace
    source = "\n".join(f"def f{i:02d}(e):\n    f{i + 1:02d}(e)" for i in range(19)) + "\ndef f19(e):\n    raise e"
    deep = {"__name__": "deep"}
    exec(compile(source, r"C:\Users\Anna\deep.py", "exec"), deep)
    chain = [RuntimeError(), ValueError(), KeyError(), IndexError(), TypeError(), ZeroDivisionError()]
    for outer, inner in zip(chain, chain[1:]):
        outer.__cause__ = inner
    error = caught(lambda: deep["f00"](chain[0]))

    trace = failure_trace(error)

    assert trace == ["RuntimeError", *[f"  deep:{2 * i + 2} in f{i:02d}" for i in range(12, 20)],
                     "ValueError", "KeyError", "IndexError"]


def crash(j):
    def diarize(*args, **kwargs):
        raise RuntimeError(SECRET)
    j.rig.engines.diarize = diarize


def model_unavailable_with_a_cause(j):
    from core.processing import ProcessingError

    def diarize(*args, **kwargs):
        try:
            raise OSError(SECRET)
        except OSError as exc:
            raise ProcessingError("diarization_model_unavailable", SECRET) from exc
    j.rig.engines.diarize = diarize


def cancel(j):
    j.rig.engines.mic_segments = Segments(101, after_first=lambda: j.pipe.write("cancel\n"))


@pytest.mark.parametrize("tweak, expected, types", [
    pytest.param(crash, {"type": "error", "kind": "failed"}, ["RuntimeError"], id="unexpected-exception"),
    pytest.param(model_unavailable_with_a_cause, {"type": "error", "kind": "diarization_model_unavailable"},
                 ["core.processing.ProcessingError", "OSError"], id="a-known-kind-with-a-cause"),
    pytest.param(cancel, {"type": "cancelled"}, None, id="cancelled"),
])
def test_the_processing_childs_error_line_carries_the_trace_and_a_cancelled_line_does_not(
        job, tweak, expected, types):
    tweak(job)

    job.run()

    (line,) = terminal_events(job.raw_events())
    trace = line.pop("trace", None)
    assert line == expected
    assert (None if trace is None else types_of(trace)) == types
    if types is not None:
        assert [t for t in trace if t.startswith("  ") and t.endswith(" in diarize")]
    assert_clean(job.out.getvalue())


def import_crash(r):
    r.decoder.files[r.files[1]] = FakeFile(r.decoder.files[r.files[1]].data, block=100000, duration=20.0,
                                           fail_after=0, error=RuntimeError(SECRET))


def import_disk_full(r):
    r.encoder.fail_on, r.encoder.error = 0, OSError(errno.ENOSPC, SECRET)


def import_cancel(r):
    fired = []

    def after_first_chunk(yielded):
        if yielded >= 62 * SR and not fired:
            fired.append(True)
            r.pipe.write("cancel\n")
        if fired:
            time.sleep(0.01)
    r.decoder.files[r.files[0]] = constant(0.25, 400 * SR, SR)
    r.decoder.before_block = after_first_chunk


@pytest.mark.parametrize("tweak, expected, expected_type", [
    pytest.param(import_crash, {"type": "error", "kind": "failed", "file": None}, "RuntimeError",
                 id="unexpected-exception"),
    pytest.param(import_disk_full, {"type": "error", "kind": "disk_full", "file": None}, "OSError (errno 28)",
                 id="disk-full-caused-by-an-os-error"),
    pytest.param(import_cancel, {"type": "cancelled"}, None, id="cancelled"),
])
def test_the_import_childs_error_line_carries_the_trace_and_a_cancelled_line_does_not(
        rig, tweak, expected, expected_type):
    tweak(rig)

    rig.run()

    (line,) = [e for e in rig.raw_events() if e["type"] in ("done", "cancelled", "error")]
    trace = line.pop("trace", None)
    assert line == expected
    if expected_type is None:
        assert trace is None
    else:
        assert expected_type in types_of(trace)
        assert [t for t in trace if t.startswith("  ")]
    assert_clean(rig.out.getvalue())


def frame_line_of_length(length):
    return "  " + "m" * (length - len("  :1 in f")) + ":1 in f"


def test_only_ascii_exception_and_frame_lines_of_bounded_length_and_count_survive_cleaning():
    from app.child_log import clean_trace
    good = ["RuntimeError", "core.devices.DeviceError", "OSError (errno 28)", "OSError (winerror 5)",
            "  app.process_job:44 in _process", "  __main__:171 in <module>", frame_line_of_length(200)]
    bad = ["Then the lich whispered", "RuntimeError: Zelphira", r"  C:\Users\Anna\x.py:3 in f",
           "  app.x:3 in f said the DM", 42, None, ["RuntimeError"], "  módulo:3 in f", frame_line_of_length(201)]
    many = [f"  app.x:{n} in f" for n in range(1, 41)]

    assert clean_trace([*bad[:4], *good, *bad[4:]]) == good
    assert clean_trace(many) == many[:36]
    assert clean_trace({"RuntimeError": "OSError"}) == []
    assert clean_trace("RuntimeError") == []


@pytest.mark.parametrize("parser, event", [
    pytest.param("parse_event", {"type": "error", "kind": "failed"}, id="processing"),
    pytest.param("parse_import_event", {"type": "error", "kind": "disk_full", "file": None}, id="import"),
])
def test_a_parser_passes_on_only_the_valid_trace_lines_and_drops_the_key_when_none_remain(parser, event):
    import app.process_runner as runner
    parse = getattr(runner, parser)

    mixed = parse(json.dumps({**event, "trace": [TRACE[0], SECRET, *TRACE[1:]]}))
    junk = parse(json.dumps({**event, "trace": [SECRET]}))

    assert mixed == {**event, "trace": TRACE}
    assert junk == event
