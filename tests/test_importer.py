import errno
import json
import os

import numpy as np
import pytest
from import_fakes import (E, NAME, ChunkEncoder, FakeDecoder, FakeFile, constant, f1, f2, import_two,
                          seed_other_session, tree_state)

CHUNK_LENGTHS = [16000, 16000, 16000, 11200]


def untouched(campaign, before):
    assert tree_state(campaign) == before


def test_two_files_are_joined_back_to_back_into_one_listed_session_of_one_second_table_chunks(tmp_path):
    pytest.importorskip("scipy.signal")
    sf = pytest.importorskip("soundfile")
    from core.recorder import FlacEncoder
    from core.session import find_unended_session, list_sessions

    campaign, _, _, _, folder = import_two(tmp_path, encoder=FlacEncoder())

    assert folder == campaign / "sessions" / NAME
    chunks = [sf.read(str(folder / "table" / f"chunk_{i:05d}.flac"), dtype="float32")[0] for i in range(4)]
    assert [len(c) for c in chunks] == CHUNK_LENGTHS
    assert not (folder / "table" / "chunk_00004.flac").exists()
    assert np.allclose(chunks[2][:8000], 0.25, atol=1 / 32767)
    assert np.allclose(chunks[2][8000:], -0.5, atol=1 / 32767)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["chunks"]["table"] == [
        {"index": 0, "file": "table/chunk_00000.flac", "start": 0, "duration": 1.0},
        {"index": 1, "file": "table/chunk_00001.flac", "start": 1, "duration": 1.0},
        {"index": 2, "file": "table/chunk_00002.flac", "start": 2, "duration": 1.0},
        {"index": 3, "file": "table/chunk_00003.flac", "start": 3, "duration": 0.7}]
    assert manifest["chunks"]["mic"] == []
    assert manifest["session_start_epoch"] == E
    assert manifest["chunk_seconds"] == 1
    assert manifest["sample_rate"] == 16000
    assert manifest["runs"] == []
    assert manifest["ended"] is True
    assert manifest["source"] == "import"
    assert not (folder / "mic").exists()
    assert list(folder.rglob("*.part")) == []
    assert list_sessions(campaign) == [(folder, "new")]
    assert find_unended_session(campaign) is None


def test_the_first_chunks_are_on_disk_and_the_manifest_is_not_while_the_decoder_is_still_being_read(tmp_path):
    session = tmp_path / "Camp" / "sessions" / NAME
    files = [tmp_path / "f1.wav", tmp_path / "f2.wav"]
    decoder = FakeDecoder({files[0]: f1(), files[1]: f2()})
    seen = []

    def before_block(yielded):
        if yielded >= 3 * 16000 and not seen:
            seen.append(((session / "table" / "chunk_00002.flac").exists(),
                         (session / "manifest.json").exists()))
    decoder.before_block = before_block

    import_two(tmp_path, decoder=decoder, encoder=ChunkEncoder())

    assert seen == [(True, False)]


def test_progress_is_reported_after_each_chunk_with_the_summed_duration_and_zero_when_one_is_unknown(
        tmp_path):
    from core.importer import ImportCancelled
    calls = []
    import_two(tmp_path / "a", on_progress=lambda done, total: calls.append((done, total)))

    assert len(calls) == 4
    assert [done for done, _ in calls] == pytest.approx([1.0, 2.0, 3.0, 3.7])
    assert [total for _, total in calls] == pytest.approx([3.7] * 4)

    unknown = FakeDecoder({tmp_path / "b" / "f1.wav": f1(), tmp_path / "b" / "f2.wav": f2(duration=None)})
    calls.clear()
    import_two(tmp_path / "b", decoder=unknown, on_progress=lambda done, total: calls.append((done, total)))
    assert [total for _, total in calls] == [0, 0, 0, 0]
    assert [done for done, _ in calls] == pytest.approx([1.0, 2.0, 3.0, 3.7])

    campaign = tmp_path / "c" / "Camp"
    seed_other_session(campaign)
    before = tree_state(campaign)
    table = campaign / "sessions" / NAME / "table"

    def two_chunks_exist():
        return table.is_dir() and len(list(table.glob("chunk_*.flac"))) >= 2

    with pytest.raises(ImportCancelled):
        import_two(tmp_path / "c", cancelled=two_chunks_exist)
    untouched(campaign, before)


def second_file_breaks_after_a_block(files):
    return {files[0]: f1(), files[1]: f2(fail_after=1)}, ChunkEncoder(), ("unreadable", 1)


def first_file_has_no_samples(files):
    return {files[0]: constant(0.25, 0, 7000), files[1]: f2()}, ChunkEncoder(), ("no_audio", 0)


def first_file_cannot_be_opened(files):
    return {files[0]: f1(fail_on_open=True), files[1]: f2()}, ChunkEncoder(), ("unreadable", 0)


def disk_full_on_the_third_chunk(files):
    full = OSError(errno.ENOSPC, "No space left on device")
    return ({files[0]: f1(), files[1]: f2()}, ChunkEncoder(fail_on=2, error=full),
            (OSError, errno.ENOSPC))


@pytest.mark.parametrize("scenario", [second_file_breaks_after_a_block, first_file_has_no_samples,
                                      first_file_cannot_be_opened, disk_full_on_the_third_chunk])
def test_a_failing_file_or_disk_leaves_the_campaign_as_it_was_and_reports_the_file_or_the_errno(
        tmp_path, scenario):
    from core.importer import ImportCancelled, ImportFailed
    campaign = tmp_path / "Camp"
    seed_other_session(campaign)
    before = tree_state(campaign)
    files = [tmp_path / "f1.wav", tmp_path / "f2.wav"]
    specs, encoder, expected = scenario(files)

    with pytest.raises(Exception) as caught:
        import_two(tmp_path, decoder=FakeDecoder(specs), encoder=encoder)

    if expected[0] is OSError:
        assert isinstance(caught.value, OSError)
        assert caught.value.errno == expected[1]
        assert not isinstance(caught.value, (ImportFailed, ImportCancelled))
    else:
        assert isinstance(caught.value, ImportFailed)
        assert (caught.value.kind, caught.value.file) == expected
    untouched(campaign, before)


BAD_NAMES = ["", ".", "..", "../x", "a/b", "a\\b", "/abs"]
BAD_EPOCHS = [float("nan"), float("inf"), float("-inf"), True, "1700000000"]


def test_a_taken_name_gets_the_next_free_suffix_and_a_bad_name_or_start_time_is_refused_before_anything_is_made(
        tmp_path):
    taken = tmp_path / "t"
    (taken / "Camp" / "sessions" / NAME).mkdir(parents=True)
    results = [import_two(taken)[4], import_two(taken)[4]]
    assert [r.name for r in results] == [f"{NAME}_2", f"{NAME}_3"]
    assert all(r.parent == taken / "Camp" / "sessions" for r in results)

    refused = tmp_path / "r"
    campaign = refused / "Camp"
    seed_other_session(campaign)
    before = tree_state(campaign)
    for name in BAD_NAMES:
        with pytest.raises(ValueError):
            import_two(refused, name=name)
        assert tree_state(campaign) == before, repr(name)
        assert sorted(os.listdir(campaign)) == ["sessions"], repr(name)
    for epoch in BAD_EPOCHS:
        with pytest.raises(ValueError):
            import_two(refused, start_epoch=epoch)
        assert tree_state(campaign) == before, repr(epoch)


def test_samples_beyond_full_scale_are_clipped_to_minus_one_and_one_before_they_reach_the_encoder(tmp_path):
    from core.importer import import_recording
    loud = np.array([1.5, -1.5, 0.25, -0.75, 2.0] * 4000, np.float32)
    files = [tmp_path / "loud.wav"]
    encoder = ChunkEncoder()
    campaign = tmp_path / "Camp"
    campaign.mkdir()
    decoder = FakeDecoder({files[0]: FakeFile(loud, block=6000, duration=len(loud) / 16000)})

    import_recording(campaign, files, name=NAME, start_epoch=E, decoder=decoder, encoder=encoder,
                     chunk_seconds=1)

    written = np.concatenate(encoder.arrays)
    assert np.array_equal(written, np.clip(loud, -1, 1))
    assert all(a.min() >= -1 and a.max() <= 1 for a in encoder.arrays)
