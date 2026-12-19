import copy
import json

import pytest
from processing_fakes import MANIFEST, entry

KEY = "cpu | 8 cores | int8 | small"
OTHER_KEY = "cuda | GTX 1660 | int8_float16 | large-v3-turbo"
HISTORY = {KEY: {"mic": [0.5], "game": [1.0, 1.5, 4.5], "speakers": [0.4, 0.6], "render": [0.02]}}
DURATIONS = {"mic": 10, "game": 100, "speakers": 30, "render": 2}


def import_manifest():
    manifest = copy.deepcopy(MANIFEST)
    manifest["chunks"]["mic"] = []
    return manifest


def table(*durations):
    chunks = [{**entry("table", i, 0.0, 1.0), "duration": d} for i, d in enumerate(durations)]
    chunks.append({k: v for k, v in entry("table", len(chunks), 0.0, 1.0).items() if k != "duration"})
    return {"chunks": {"table": chunks}}


def write(path, data):
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def raw_devices(path):
    return json.loads(path.read_text(encoding="utf-8"))["devices"]


def assert_history(got, want):
    assert list(got) == list(want)
    for key in want:
        assert set(got[key]) == set(want[key]), key
        for stage in want[key]:
            assert got[key][stage] == pytest.approx(want[key][stage]), (key, stage)


@pytest.mark.parametrize("manifest, track, expected", [
    pytest.param(MANIFEST, "mic", 20.0, id="mic-chunks-add-up"),
    pytest.param(MANIFEST, "table", 50.0, id="table-chunks-add-up"),
    pytest.param(import_manifest(), "mic", 0.0, id="an-import-has-no-mic-chunks"),
    pytest.param(table(10.0, "x", True, -5, float("nan")), "table", 10.0,
                 id="bool-negative-nan-text-and-missing-durations-are-skipped"),
    pytest.param({}, "table", 0.0, id="no-chunks-at-all"),
    pytest.param({"chunks": {"mic": [{**entry("mic", 0, 0.0, 10.0)}, {**entry("mic", 1, 100.0, 10.0)}]}},
                 "mic", 20.0, id="a-resume-gap-is-not-counted"),
])
def test_a_track_length_is_the_sum_of_its_valid_chunk_durations_and_never_raises(manifest, track, expected):
    from core.run_history import track_seconds
    assert track_seconds(manifest, track) == pytest.approx(expected)


def facts(gpu_name=None, cc=(6, 1), cores=8):
    from core.hardware import GpuInfo, HardwareFacts
    gpu = None if gpu_name is None else GpuInfo(gpu_name, cc, 6144)
    return HardwareFacts(gpu, cores, 0)


def key_for(f, model):
    from core.hardware import assess
    from core.run_history import device_key
    return device_key(f, assess(f), model)


@pytest.mark.parametrize("a, b, same", [
    pytest.param((facts("GTX 1060"), "small"), (facts("GTX 1060"), "small"), True, id="same-inputs"),
    pytest.param((facts("GTX 1060"), "small"), (facts("GTX 1660"), "small"), False, id="another-gpu"),
    pytest.param((facts("GTX 1060"), "small"), (facts("GTX 1060"), "large-v3-turbo"), False,
                 id="another-model"),
    pytest.param((facts(cores=8), "small"), (facts(cores=4), "small"), False, id="cpu-run-another-core-count"),
    pytest.param((facts(cores=8), "small"), (facts("Old card", cc=(5, 0), cores=8), "small"), True,
                 id="an-unusable-gpu-is-the-same-as-no-gpu"),
    pytest.param((facts("GTX 1060", cores=8), "small"), (facts("GTX 1060", cores=4), "small"), True,
                 id="gpu-run-ignores-the-core-count"),
])
def test_the_device_key_separates_gpu_model_and_cpu_cores_but_only_where_the_run_uses_them(a, b, same):
    assert (key_for(*a) == key_for(*b)) is same


@pytest.mark.parametrize("content, want", [
    pytest.param(None, {}, id="missing-file"),
    pytest.param("not json", {}, id="not-json"),
    pytest.param("[]", {}, id="a-list-at-the-top"),
    pytest.param({"devices": []}, {}, id="devices-is-a-list"),
    pytest.param({"devices": {"bad": "text", KEY: {"game": [1.0]}}}, {KEY: {"game": [1.0]}},
                 id="a-device-that-is-not-a-dict-is-dropped-and-the-rest-kept"),
    pytest.param({"devices": {KEY: {"game": [1.0, "x", True, -1, 2.0], "chime": [1.0]}}},
                 {KEY: {"game": [1.0, 2.0]}}, id="unknown-stages-and-bad-ratios-are-dropped"),
])
def test_loading_a_history_file_never_raises_and_keeps_only_valid_devices_stages_and_ratios(
        tmp_path, content, want):
    from core.run_history import load_history
    path = tmp_path / "processing_times.json"
    if content is not None:
        write(path, content)
    assert load_history(path) == want


@pytest.mark.parametrize("key, manifest, want", [
    pytest.param(KEY, MANIFEST, {"mic": 10.0, "game": 75.0, "speakers": 25.0, "render": 1.0},
                 id="x1-the-median-of-each-list-times-its-track"),
    pytest.param(OTHER_KEY, MANIFEST, {}, id="x2-another-key-knows-nothing"),
    pytest.param(OTHER_KEY, import_manifest(), {"mic": 0.0}, id="x3-an-empty-track-needs-no-history"),
    pytest.param(KEY, import_manifest(), {"mic": 0.0, "game": 75.0, "speakers": 25.0, "render": 1.0},
                 id="x4-an-empty-mic-track-is-zero-beside-the-known-stages"),
])
def test_the_expected_seconds_are_the_median_ratio_times_the_track_and_zero_for_an_empty_track(key, manifest, want):
    from core.run_history import expected_seconds
    assert expected_seconds(HISTORY, key, manifest) == pytest.approx(want)


def test_recording_a_first_run_writes_one_ratio_per_stage_atomically(tmp_path):
    from core.run_history import load_history, record_run
    path = tmp_path / "processing_times.json"

    record_run(path, KEY, MANIFEST, DURATIONS)

    assert_history(load_history(path), {KEY: {"mic": [0.5], "game": [2.0], "speakers": [0.6], "render": [0.04]}})
    assert list(tmp_path.iterdir()) == [path]


def test_only_the_last_five_ratios_of_a_stage_are_kept_with_the_oldest_dropped(tmp_path):
    from core.run_history import load_history, record_run
    path = tmp_path / "processing_times.json"
    write(path, {"devices": {KEY: {"game": [1.0, 2.0, 3.0, 4.0, 5.0]}}})

    record_run(path, KEY, MANIFEST, {"game": 300})

    assert_history(load_history(path), {KEY: {"game": [2.0, 3.0, 4.0, 5.0, 6.0]}})


def test_a_stage_on_an_empty_track_records_nothing_so_an_import_never_gets_a_mic_ratio(tmp_path):
    from core.run_history import load_history, record_run
    path = tmp_path / "processing_times.json"

    record_run(path, KEY, import_manifest(), {"mic": 0.01, "game": 100})

    assert_history(load_history(path), {KEY: {"game": [2.0]}})


@pytest.mark.parametrize("durations", [
    pytest.param({}, id="no-durations"),
    pytest.param({"game": -1}, id="negative"),
    pytest.param({"game": float("nan")}, id="not-a-number"),
])
def test_a_run_with_nothing_valid_to_record_writes_nothing_and_leaves_an_existing_file_byte_identical(
        tmp_path, durations):
    from core.run_history import record_run
    path = tmp_path / "processing_times.json"
    record_run(path, KEY, MANIFEST, durations)
    assert not path.exists()

    existing = '{"devices": {"k": {"game": [1.0]}},   "x": 1}'
    write(path, existing)
    record_run(path, KEY, MANIFEST, durations)

    assert path.read_bytes() == existing.encode("utf-8")


def test_a_ninth_device_pushes_out_the_least_recently_updated_and_an_updated_one_moves_to_the_end(tmp_path):
    from core.run_history import record_run
    path = tmp_path / "processing_times.json"
    keys = [f"k{i}" for i in range(1, 9)]
    write(path, {"devices": {k: {"game": [float(i)]} for i, k in enumerate(keys, start=1)}})

    record_run(path, "k1", MANIFEST, {"game": 100})
    record_run(path, "k9", MANIFEST, {"game": 100})

    devices = raw_devices(path)
    assert list(devices) == ["k3", "k4", "k5", "k6", "k7", "k8", "k1", "k9"]
    assert {k: devices[k] for k in keys[2:8]} == {f"k{i}": {"game": [float(i)]} for i in range(3, 9)}
    assert devices["k1"]["game"] == pytest.approx([1.0, 2.0])


def test_recording_into_a_file_with_junk_rewrites_it_with_only_valid_entries(tmp_path):
    from core.run_history import record_run
    path = tmp_path / "processing_times.json"
    write(path, {"devices": {"junk": "text", KEY: {"game": [1.0], "chime": [5.0], "mic": ["x", 0.5]}}})

    record_run(path, KEY, MANIFEST, {"game": 100})

    assert set(json.loads(path.read_text(encoding="utf-8"))) == {"devices"}
    assert_history(raw_devices(path), {KEY: {"game": [1.0, 2.0], "mic": [0.5]}})
