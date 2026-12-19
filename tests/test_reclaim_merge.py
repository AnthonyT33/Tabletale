from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from storage_fakes import (SR, FakeAudio, build_session, chunk_files, flac_writer, read_manifest,
                           rewrite_manifest, samples_for, snapshot, tree_bytes, write_sized)

KEPT_TOP_LEVEL = {"speakers", "work", "clips", "transcript.md", "transcript.json", "for_ai.md",
                  "session_notes.md", "speakers.json"}


def timeline(session, manifest, track, decode):
    from core.timeline import assemble_track
    return assemble_track(manifest, track, lambda e: decode(Path(session) / e["file"])).astype(np.int16)


def decode_flac(path):
    import soundfile
    return soundfile.read(str(path), dtype="int16")[0]


def decode_raw(path):
    return np.frombuffer(Path(path).read_bytes(), "<i2")


@pytest.fixture
def real_merge(tmp_path):
    pytest.importorskip("soundfile")
    from core.session_storage import reclaim_raw_audio
    built = build_session(tmp_path, writer=flac_writer)
    flac_writer(built.session / "mic" / "chunk_00099.flac", np.full(SR, 20000, np.int16))
    write_sized(built.session / "table" / "chunk_00005.flac.part", 97)
    before = read_manifest(built.session)
    state = SimpleNamespace(
        built=built, session=built.session, before=before,
        expected={t: timeline(built.session, before, t, decode_flac) for t in ("mic", "table")},
        speakers=snapshot(built.session / "speakers"),
        removed=sum(p.stat().st_size for p in chunk_files(built.session)),
        bytes_before=tree_bytes(built.session))
    state.freed = reclaim_raw_audio(built.session, "merge")
    return state


def test_merging_writes_one_lossless_16k_mono_flac_per_track_equal_to_the_gap_padded_timeline(real_merge):
    import soundfile
    for track in ("mic", "table"):
        path = real_merge.session / f"{track}.flac"
        info = soundfile.info(str(path))
        assert (info.samplerate, info.channels, info.subtype, info.format) == (SR, 1, "PCM_16", "FLAC")
        merged = decode_flac(path)
        assert merged.dtype == np.int16
        assert np.array_equal(merged, real_merge.expected[track])
    assert chunk_files(real_merge.session) == []
    assert not (real_merge.session / "mic").exists()
    assert not (real_merge.session / "table").exists()
    assert snapshot(real_merge.session / "speakers") == real_merge.speakers


def test_merging_rewrites_each_track_as_one_manifest_entry_and_keeps_every_other_key(real_merge):
    after = read_manifest(real_merge.session)
    assert after["chunks"]["mic"] == [{"index": 4, "file": "mic.flac", "start": 0.0, "duration": 5.0}]
    assert after["chunks"]["table"] == [{"index": 4, "file": "table.flac", "start": 0.0, "duration": 5.0}]
    assert after["raw_audio"] == "merged"
    others = {k: v for k, v in real_merge.before.items() if k != "chunks"}
    assert {k: v for k, v in after.items() if k not in ("chunks", "raw_audio")} == others


def test_the_merged_manifest_reads_back_through_the_real_codec_to_the_same_timeline(real_merge):
    after = read_manifest(real_merge.session)
    for track in ("mic", "table"):
        again = timeline(real_merge.session, after, track, decode_flac)
        expected = real_merge.expected[track]
        common = min(len(again), len(expected))
        assert abs(len(again) - len(expected)) <= 16
        assert np.array_equal(again[:common], expected[:common])
        assert not again[common:].any()


def test_merge_returns_the_measured_net_bytes_not_the_size_of_the_removed_files(real_merge):
    assert real_merge.freed == real_merge.bytes_before - tree_bytes(real_merge.session)
    assert real_merge.freed != real_merge.removed


def test_merge_streams_in_blocks_of_at_most_one_chunk_including_the_resume_gap_silence(tmp_path):
    from core.session_storage import reclaim_raw_audio
    starts = [0.0, 1.0, 2.0, 13.0, 14.0]
    layout = {t: [(i, s, samples_for(10 * i + k)) for i, s in enumerate(starts)]
              for k, t in enumerate(("mic", "table"))}
    built = build_session(tmp_path, layout)
    before = read_manifest(built.session)
    expected = {t: timeline(built.session, before, t, decode_raw) for t in ("mic", "table")}
    audio = FakeAudio()
    reclaim_raw_audio(built.session, "merge", audio=audio)
    for track in ("mic", "table"):
        (name,) = [n for n in audio.blocks if n.startswith(track)]
        assert max(audio.blocks[name]) <= SR
        assert sum(audio.blocks[name]) == 15 * SR + 1
        assert np.array_equal(decode_raw(built.session / f"{track}.flac"), expected[track])


def test_a_track_with_no_listed_chunks_gets_no_merged_file_and_stays_empty(tmp_path):
    from core.session_storage import reclaim_raw_audio
    built = build_session(tmp_path, {"mic": [(0, 0.0, samples_for(1)), (1, 1.0, samples_for(2))]})
    audio = FakeAudio()
    reclaim_raw_audio(built.session, "merge", audio=audio)
    assert [p.name.split(".")[0] for p in audio.opened] == ["mic"]
    assert (built.session / "mic.flac").is_file()
    assert not (built.session / "table.flac").exists()
    after = read_manifest(built.session)
    assert after["chunks"]["table"] == []
    assert [e["file"] for e in after["chunks"]["mic"]] == ["mic.flac"]
    assert after["raw_audio"] == "merged"


@pytest.mark.parametrize("failure", ["table_write_runs_out_of_space", "mic_frame_count_short",
                                     "table_chunk_unreadable"])
def test_a_failed_merge_leaves_the_session_exactly_as_it_was(tmp_path, failure):
    from core.session_storage import StorageError, reclaim_raw_audio
    built = build_session(tmp_path)
    audio, kind = {
        "table_write_runs_out_of_space": (FakeAudio(fail_write="table"), "write_failed"),
        "mic_frame_count_short": (FakeAudio(short={"mic": 1}), "write_failed"),
        "table_chunk_unreadable": (FakeAudio(fail_read="table/chunk_00000"), "audio_unreadable"),
    }[failure]
    before = snapshot(built.root)
    with pytest.raises(StorageError) as caught:
        reclaim_raw_audio(built.session, "merge", audio=audio)
    assert caught.value.kind == kind
    assert snapshot(built.root) == before


@pytest.mark.parametrize("damage", ["missing", "corrupt", "48khz", "outside_the_session"])
def test_a_merge_that_cannot_read_a_listed_chunk_refuses_and_changes_nothing(tmp_path, damage):
    pytest.importorskip("soundfile")
    from core.session_storage import StorageError, reclaim_raw_audio
    built = build_session(tmp_path, writer=flac_writer)
    victim = built.session / "mic" / "chunk_00001.flac"
    flac_writer(built.root / "sessions" / "outside.flac", samples_for(9))
    if damage == "missing":
        victim.unlink()
    elif damage == "corrupt":
        victim.write_bytes(b"not a flac file at all")
    elif damage == "48khz":
        flac_writer(victim, samples_for(8), rate=48000)
    else:
        def point_outside(data):
            data["chunks"]["mic"][1]["file"] = "../outside.flac"
        rewrite_manifest(built.session, point_outside)
    before = snapshot(built.root)
    with pytest.raises(StorageError) as caught:
        reclaim_raw_audio(built.session, "merge")
    assert caught.value.kind == "audio_unreadable"
    assert snapshot(built.root) == before


@pytest.mark.parametrize("start", ["chunks", "merged"])
def test_delete_removes_all_track_audio_and_empties_the_manifest_lists_but_keeps_everything_else(
        tmp_path, start):
    from core.session_storage import reclaim_raw_audio
    built = build_session(tmp_path)
    if start == "merged":
        reclaim_raw_audio(built.session, "merge", audio=FakeAudio())
    before_manifest = read_manifest(built.session)
    kept = {k: v for k, v in snapshot(built.session).items() if k.split("/")[0] in KEPT_TOP_LEVEL}
    bytes_before = tree_bytes(built.session)
    freed = reclaim_raw_audio(built.session, "delete", audio=FakeAudio())
    session = built.session
    assert chunk_files(session) == []
    assert not any((session / n).exists() for n in ("mic", "table", "mic.flac", "table.flac"))
    after = read_manifest(session)
    assert after["chunks"] == {"mic": [], "table": []}
    assert after["raw_audio"] == "deleted"
    assert ({k: v for k, v in after.items() if k not in ("chunks", "raw_audio")}
            == {k: v for k, v in before_manifest.items() if k not in ("chunks", "raw_audio")})
    assert {k: v for k, v in snapshot(session).items() if k.split("/")[0] in KEPT_TOP_LEVEL} == kept
    assert freed == bytes_before - tree_bytes(session)
    assert freed > 0
