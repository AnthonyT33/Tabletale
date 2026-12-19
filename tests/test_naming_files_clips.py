import os

import pytest


def session_with(tmp_path, names):
    session = tmp_path / "session"
    (session / "speakers").mkdir(parents=True)
    for name in names:
        (session / "speakers" / name).write_bytes(b"clip")
    return session


def clip_names(session, label):
    from app.naming_files import clip_paths
    paths = clip_paths(session, label)
    assert all(p.is_file() for p in paths)
    assert {p.resolve().parent for p in paths} <= {(session / "speakers").resolve()}
    return [p.name for p in paths]


def test_clip_paths_lists_the_first_four_clips_of_a_voice_in_order_and_ignores_a_fifth(tmp_path):
    names = ["SPEAKER_01.flac", "SPEAKER_01.2.flac", "SPEAKER_01.3.flac", "SPEAKER_01.4.flac", "SPEAKER_01.5.flac"]
    session = session_with(tmp_path, names)

    assert clip_names(session, "SPEAKER_01") == names[:4]


def test_clip_paths_skips_a_missing_clip_without_hiding_the_ones_after_it(tmp_path):
    session = session_with(tmp_path, ["SPEAKER_00.flac", "SPEAKER_00.3.flac"])

    assert clip_names(session, "SPEAKER_00") == ["SPEAKER_00.flac", "SPEAKER_00.3.flac"]


def test_clip_paths_needs_no_first_clip_and_skips_a_name_that_is_a_folder(tmp_path):
    session = session_with(tmp_path, ["SPEAKER_02.3.flac"])
    (session / "speakers" / "SPEAKER_02.2.flac").mkdir()

    assert clip_names(session, "SPEAKER_02") == ["SPEAKER_02.3.flac"]


@pytest.mark.skipif(os.name == "nt", reason="creating a symlink needs a privilege on Windows")
def test_clip_paths_leaves_out_a_clip_that_is_a_link_to_a_file_outside_the_speakers_folder(tmp_path):
    session = session_with(tmp_path, ["SPEAKER_00.flac"])
    outside = tmp_path / "outside.flac"
    outside.write_bytes(b"not a clip of this session")
    (session / "speakers" / "SPEAKER_00.2.flac").symlink_to(outside)

    assert clip_names(session, "SPEAKER_00") == ["SPEAKER_00.flac"]


def test_clip_paths_refuses_a_label_that_climbs_out_of_the_speakers_folder(tmp_path):
    session = session_with(tmp_path, [])
    (session / "x.flac").write_bytes(b"clip")
    (session / "x.2.flac").write_bytes(b"clip")

    assert clip_names(session, "../x") == []
