from pathlib import Path

import pytest
from lean_fakes import HeldSubmit, immediate, message
from storage_fakes import write_sized


@pytest.mark.parametrize("size, text", [
    pytest.param(0, "0 KB", id="zero"),
    pytest.param(-5, "0 KB", id="negative-is-zero"),
    pytest.param(1, "1 KB", id="one-byte-rounds-up"),
    pytest.param(1024, "1 KB", id="exactly-one-kilobyte"),
    pytest.param(1025, "2 KB", id="one-over-rounds-up"),
    pytest.param(1000000, "977 KB", id="base-1024-not-1000"),
    pytest.param(1048575, "1024 KB", id="just-under-a-megabyte-stays-in-kilobytes"),
    pytest.param(1048576, "1.0 MB", id="exactly-a-megabyte"),
    pytest.param(1572864, "1.5 MB", id="one-and-a-half-megabytes"),
    pytest.param(1073741824, "1.0 GB", id="exactly-a-gigabyte"),
    pytest.param(5583457485, "5.2 GB", id="gigabytes-to-one-decimal"),
])
def test_format_size_uses_windows_style_1024_units(size, text):
    from app.storage_sizes import format_size
    assert format_size(size) == text


def sizes_with(submit, **seams):
    from app.storage_sizes import SessionSizes
    return SessionSizes(submit, **seams)


def tree(root, spec):
    """spec maps a session folder name to the byte length of its transcript; the manifest adds 2 bytes."""
    root = Path(root)
    paths = []
    for name, length in spec.items():
        folder = root / "sessions" / name
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text("{}", encoding="utf-8")
        write_sized(folder / "transcript.md", length)
        paths.append(folder)
    return root, paths


def test_known_sessions_get_their_measured_size_and_the_campaign_gets_the_total_caption(tmp_path):
    from core.session_storage import session_size
    root, (a, b) = tree(tmp_path / "Camp", {"A": 1048574, "B": 524286})
    sizes = sizes_with(immediate)

    sizes.request(root, [a, b])
    sizes.poll()

    assert sizes.size_of(a) == session_size(a)
    assert sizes.size_of(b) == session_size(b)
    assert (sizes.size_of(a).total, sizes.size_of(b).total) == (1048576, 524288)
    assert sizes.campaign_text() == message("storage_campaign_total", size="1.5\u00a0MB")


def test_the_caption_cannot_wrap_between_the_number_and_its_unit(tmp_path):
    sizes = sizes_with(immediate, **fakes({"Camp": 4509715661}))

    sizes.request(tmp_path / "Camp", [])
    sizes.poll()

    assert sizes.campaign_text() == "Campaign size: 4.2\u00a0GB"


def test_with_no_campaign_the_caption_is_empty_before_and_after_a_request_for_none(tmp_path):
    sizes = sizes_with(immediate)
    sizes.poll()
    assert sizes.campaign_text() == ""

    sizes.request(None, [])
    sizes.poll()

    assert sizes.campaign_text() == ""
    assert sizes.size_of(tmp_path / "A") is None


def fakes(campaign_bytes=None, session_bytes=None):
    from core.session_storage import StorageSize
    return {
        "measure_session": lambda p: StorageSize(0, 0, (session_bytes or {})[Path(p).name]),
        "measure_campaign": lambda c: StorageSize(0, 0, (campaign_bytes or {})[Path(c).name]),
    }


def test_while_a_job_is_pending_the_caption_says_measuring_and_no_size_shows_until_it_finishes(tmp_path):
    submit = HeldSubmit()
    sizes = sizes_with(submit, **fakes({"Camp": 1048576}, {"A": 2048}))
    a = tmp_path / "Camp" / "sessions" / "A"

    sizes.request(tmp_path / "Camp", [a])
    sizes.poll()

    assert sizes.campaign_text() == message("storage_campaign_working")
    assert sizes.size_of(a) is None

    submit.release_all()
    sizes.poll()

    assert sizes.campaign_text() == message("storage_campaign_total", size="1.0\u00a0MB")
    assert sizes.size_of(a).total == 2048


@pytest.mark.parametrize("order", [
    pytest.param(("A", "B"), id="the-older-job-finishes-first"),
    pytest.param(("B", "A"), id="the-older-job-finishes-last"),
])
def test_only_the_newest_request_ever_shows_and_an_older_jobs_values_are_dropped(tmp_path, order):
    submit = HeldSubmit()
    sizes = sizes_with(submit, **fakes({"CampA": 1048576, "CampB": 2097152}, {"a1": 1024, "b1": 3072}))
    a1 = tmp_path / "CampA" / "sessions" / "a1"
    b1 = tmp_path / "CampB" / "sessions" / "b1"
    sizes.request(tmp_path / "CampA", [a1])
    sizes.request(tmp_path / "CampB", [b1])
    job = {"A": submit.futures[0], "B": submit.futures[1]}
    total_b = message("storage_campaign_total", size="2.0\u00a0MB")

    job[order[0]].release()
    sizes.poll()
    if order[0] == "A":
        assert sizes.campaign_text() == message("storage_campaign_working")
        assert sizes.size_of(b1) is None
    else:
        assert sizes.campaign_text() == total_b

    job[order[1]].release()
    sizes.poll()

    assert sizes.campaign_text() == total_b
    assert sizes.size_of(b1).total == 3072
    assert sizes.size_of(a1) is None


def test_a_failed_campaign_measurement_says_unknown_hides_every_size_and_a_later_request_recovers(tmp_path):
    from core.session_storage import StorageSize
    failing = {"on": True}

    def campaign(path):
        if failing["on"]:
            raise OSError("disk went away")
        return StorageSize(0, 0, 1048576)
    sizes = sizes_with(immediate, measure_session=lambda p: StorageSize(0, 0, 4096), measure_campaign=campaign)
    a = tmp_path / "Camp" / "sessions" / "A"

    sizes.request(tmp_path / "Camp", [a])
    sizes.poll()

    assert sizes.campaign_text() == message("storage_campaign_unknown")
    assert sizes.size_of(a) is None

    failing["on"] = False
    sizes.request(tmp_path / "Camp", [a])
    sizes.poll()

    assert sizes.campaign_text() == message("storage_campaign_total", size="1.0\u00a0MB")
    assert sizes.size_of(a).total == 4096
