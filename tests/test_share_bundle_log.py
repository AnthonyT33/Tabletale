import zipfile

import pytest
from test_share_bundle import TEXT, audio_session, bundle, members, named


@pytest.mark.parametrize("with_audio", [False, True], ids=["text-only", "with-audio"])
def test_the_processing_log_in_the_work_folder_never_goes_into_the_share_bundle(tmp_path, with_audio):
    built, audio = audio_session(tmp_path, "merged")
    work = built.session / "work"
    work.mkdir(exist_ok=True)
    (work / "processing-log.txt").write_text("== app.process_job started ==\nTraceback\n", encoding="utf-8")

    bundle(built, include_audio=with_audio)

    assert members(built.out) == named(*TEXT, *(audio if with_audio else []))
    with zipfile.ZipFile(built.out) as zf:
        assert not [name for name in zf.namelist() if "processing-log" in name or "work" in name.split("/")]
