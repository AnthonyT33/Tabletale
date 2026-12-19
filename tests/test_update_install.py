import hashlib
import sys

import pytest
from update_fakes import (BODY, INSTALLER, VERSION_INPUTS, FakeClient, RecordingLaunch,
                          checksum_line, checksum_url, installer_file, installer_url, make_release,
                          pending_path, read_pending, write_pending)

NAME = "Tabletale-Setup-0.2.0.exe"
DIGEST = hashlib.sha256(b"contract").hexdigest()
CONTRACT_LINE = (DIGEST + "  " + NAME + "\n").encode("ascii")


@pytest.mark.parametrize("name, data, expected", [
    ("the exact contract line", CONTRACT_LINE, DIGEST),
    ("one space", (DIGEST + " " + NAME + "\n").encode(), None),
    ("uppercase hex", (DIGEST.upper() + "  " + NAME + "\n").encode(), None),
    ("CRLF", (DIGEST + "  " + NAME + "\r\n").encode(), None),
    ("no trailing LF", (DIGEST + "  " + NAME).encode(), None),
    ("a second line", CONTRACT_LINE + CONTRACT_LINE, None),
    ("a star before the name", (DIGEST + " *" + NAME + "\n").encode(), None),
    ("a star after the two spaces", (DIGEST + "  *" + NAME + "\n").encode(), None),
    ("the name of another version", (DIGEST + "  Tabletale-Setup-0.2.1.exe\n").encode(), None),
    ("a short digest", (DIGEST[:63] + "  " + NAME + "\n").encode(), None),
    ("a long digest", (DIGEST + "0  " + NAME + "\n").encode(), None),
    ("a non-hex digest", ("g" + DIGEST[1:] + "  " + NAME + "\n").encode(), None),
    ("trailing spaces", (DIGEST + "  " + NAME + " \n").encode(), None),
    ("non-ASCII bytes", CONTRACT_LINE + b"\xff", None),
    ("empty", b"", None),
])
def test_parse_checksum_accepts_exactly_the_published_line_and_no_looser_shape(name, data, expected):
    from core.update_install import parse_checksum
    assert parse_checksum(data, NAME) == expected, name


def run_download(tmp_path, client=None, release=None, *, dest=None, cancelled=lambda: False):
    from core.update_install import download_installer
    dest = tmp_path / "dl" if dest is None else dest
    calls = []
    client = client if client is not None else FakeClient()
    release = release if release is not None else make_release()
    path = download_installer(release, dest, client, lambda received, total: calls.append((received, total)),
                              cancelled)
    return path, calls, client, dest


def names(folder):
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def test_download_installer_replaces_a_stale_folder_with_the_verified_installer_and_reports_rising_progress(tmp_path):
    dest = tmp_path / "dl"
    dest.mkdir()
    (dest / "old.exe").write_bytes(b"old")

    path, calls, client, _ = run_download(tmp_path, dest=dest)

    assert path == dest / "Tabletale-Setup-0.2.0.exe"
    assert path.read_bytes() == INSTALLER
    assert names(dest) == ["Tabletale-Setup-0.2.0.exe"]
    received = [r for r, _ in calls]
    assert received == sorted(received) and len(received) >= 2
    assert calls[-1] == (len(INSTALLER), len(INSTALLER))
    assert client.kinds() == ["get_bytes", "stream"]
    assert client.calls[0][1] == checksum_url() and client.calls[0][2] <= 1024
    assert client.calls[1][1] == installer_url()


def test_download_installer_creates_the_folder_when_it_does_not_exist_yet(tmp_path):
    dest = tmp_path / "temp" / "Tabletale-update"
    path, _, _, _ = run_download(tmp_path, dest=dest)
    assert path.read_bytes() == INSTALLER
    assert names(dest) == ["Tabletale-Setup-0.2.0.exe"]


def test_download_installer_names_the_file_from_the_release_version_not_from_the_url(tmp_path):
    release = make_release(url="https://github.com/x/y/releases/download/v0.2.0/evil..%5C..%5Cx.exe")
    path, _, _, dest = run_download(tmp_path, release=release)
    assert path == dest / "Tabletale-Setup-0.2.0.exe"
    assert names(dest) == ["Tabletale-Setup-0.2.0.exe"]


def test_a_digest_mismatch_or_a_malformed_checksum_leaves_no_installer_and_never_streams_on_a_bad_checksum(tmp_path):
    from core.update_install import download_installer
    from core.update_check import UpdateError
    dest = tmp_path / "dl"
    other = checksum_line(b"some other bytes")
    client = FakeClient(checksum=other)
    with pytest.raises(UpdateError) as caught:
        download_installer(make_release(), dest, client, lambda r, t: None, lambda: False)
    assert caught.value.kind == "mismatch"
    assert client.kinds() == ["get_bytes", "stream"]
    assert names(dest) == []

    for bad in (b"not a checksum\n", checksum_line().replace(b"  ", b" "), b"", checksum_line() + checksum_line()):
        client = FakeClient(checksum=bad)
        with pytest.raises(UpdateError) as caught:
            download_installer(make_release(), dest, client, lambda r, t: None, lambda: False)
        assert caught.value.kind == "mismatch", bad
        assert "stream" not in client.kinds(), bad
        assert names(dest) == [], bad


def test_a_checksum_line_for_another_version_is_a_mismatch_even_when_the_digest_is_right(tmp_path):
    from core.update_check import UpdateError
    from core.update_install import download_installer
    client = FakeClient(checksum=checksum_line(INSTALLER, "0.2.1"))
    with pytest.raises(UpdateError) as caught:
        download_installer(make_release(), tmp_path / "dl", client, lambda r, t: None, lambda: False)
    assert caught.value.kind == "mismatch"
    assert "stream" not in client.kinds()


def test_cancelling_a_network_error_mid_stream_or_an_unusable_folder_ends_with_the_right_error_and_no_files(tmp_path):
    from core.update_check import UpdateError
    from core.update_install import UpdateCancelled, download_installer

    seen = []
    dest = tmp_path / "cancel"
    with pytest.raises(UpdateCancelled):
        download_installer(make_release(), dest, FakeClient(), lambda r, t: seen.append(r), lambda: bool(seen))
    assert names(dest) == []
    assert len(seen) == 1

    dest = tmp_path / "offline"
    client = FakeClient(stream_error=(1, UpdateError("offline")))
    with pytest.raises(UpdateError) as caught:
        download_installer(make_release(), dest, client, lambda r, t: None, lambda: False)
    assert caught.value.kind == "offline"
    assert names(dest) == []

    blocker = tmp_path / "a_file"
    blocker.write_bytes(b"x")
    with pytest.raises(UpdateError) as caught:
        download_installer(make_release(), blocker, FakeClient(), lambda r, t: None, lambda: False)
    assert caught.value.kind == "disk"
    assert blocker.is_file() and blocker.read_bytes() == b"x"


def test_installer_argv_is_the_path_then_the_silent_flags_in_order():
    from core.update_install import installer_argv
    path = "C:\\Temp\\Tabletale-update\\Tabletale-Setup-0.2.0.exe"
    assert installer_argv(path) == [path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", "/SP-",
                                    "/FROMAPP=1"]


def test_hand_over_writes_the_pending_file_before_launching_once_with_the_silent_argv(tmp_path):
    from core.update_install import hand_over, installer_argv
    settings = tmp_path / "settings"
    installer = tmp_path / "dl" / "Tabletale-Setup-0.2.0.exe"
    seen = []

    def before(argv):
        seen.append(read_pending(settings))

    launch = RecordingLaunch(before=before)
    hand_over(installer, make_release(), "0.1.0", settings, launch)

    assert seen == [{"version": "0.2.0", "from_version": "0.1.0", "notes": BODY}]
    assert launch.calls == [installer_argv(installer)]
    assert read_pending(settings) == {"version": "0.2.0", "from_version": "0.1.0", "notes": BODY}


def test_hand_over_removes_the_pending_file_and_raises_launch_when_the_installer_cannot_start(tmp_path):
    from core.update_check import UpdateError
    from core.update_install import hand_over
    settings = tmp_path / "settings"
    launch = RecordingLaunch(error=OSError("not a valid Win32 application"))
    with pytest.raises(UpdateError) as caught:
        hand_over(tmp_path / "x.exe", make_release(), "0.1.0", settings, launch)
    assert caught.value.kind == "launch"
    assert len(launch.calls) == 1
    assert not pending_path(settings).exists()


def pending_with(tmp_path, raw=None, **fields):
    settings = tmp_path / "settings"
    if raw is None:
        write_pending(settings, **fields)
    else:
        settings.mkdir()
        pending_path(settings).write_text(raw, encoding="utf-8")
    return settings


def test_pending_outcome_without_a_file_is_none_and_the_running_version_picks_updated_or_unfinished(tmp_path):
    from core.update_install import pending_outcome
    assert pending_outcome(tmp_path / "nothing", "0.1.0") is None

    settings = pending_with(tmp_path)
    updated = pending_outcome(settings, "0.2.0")
    assert (updated.kind, updated.version, updated.from_version, updated.notes) == (
        "updated", "0.2.0", "0.1.0", BODY)
    assert pending_path(settings).is_file()

    unfinished = pending_outcome(settings, "0.1.0")
    assert (unfinished.kind, unfinished.version, unfinished.from_version) == ("unfinished", "0.2.0", "0.1.0")


@pytest.mark.parametrize("name, raw, fields, running", [
    ("an unrelated running version", None, {}, "0.3.0"),
    ("an older running version", None, {}, "0.0.9"),
    ("bad JSON", "{not json", {}, "0.2.0"),
    ("a JSON list", "[]", {}, "0.2.0"),
    ("a v-prefixed version", None, {"version": "v0.2.0"}, "0.2.0"),
    ("a short from_version", None, {"from_version": "0.1"}, "0.1.0"),
    ("notes that are not text", None, {"notes": 5}, "0.2.0"),
    ("a missing key", '{"version": "0.2.0", "notes": "n"}', {}, "0.2.0"),
])
def test_pending_outcome_deletes_a_file_it_cannot_trust_and_returns_none(tmp_path, name, raw, fields, running):
    from core.update_install import pending_outcome
    settings = pending_with(tmp_path, raw, **fields)
    assert pending_outcome(settings, running) is None, name
    assert not pending_path(settings).exists(), name


def test_finish_pending_removes_the_pending_file_and_the_download_folder_and_can_run_twice(tmp_path):
    from core.update_install import finish_pending, pending_outcome
    settings = pending_with(tmp_path)
    download = tmp_path / "temp" / "Tabletale-update"
    download.mkdir(parents=True)
    (download / "Tabletale-Setup-0.2.0.exe").write_bytes(b"x")
    (download / "Tabletale-Setup-0.2.0.exe.part").write_bytes(b"y")
    assert pending_outcome(settings, "0.2.0").kind == "updated"

    finish_pending(settings, download)
    assert not pending_path(settings).exists()
    assert not download.exists()

    finish_pending(settings, download)


def test_the_non_windows_mutex_is_a_none_handle_and_a_failed_windows_call_never_raises():
    from core.update_install import hold_app_mutex
    assert hold_app_mutex("linux") is None
    assert hold_app_mutex("darwin") is None
    if sys.platform != "win32":
        assert hold_app_mutex("win32") is None


def test_the_installer_name_checksum_suffix_and_version_rule_agree_with_the_release_and_build_tools():
    from tools import build_installer, release

    from core import update_check
    from core.update_check import parse_version
    for version in ("0.2.0", "10.0.1"):
        assert update_check.installer_name(version) == build_installer.installer_name(version) == installer_file(version)
    assert update_check.CHECKSUM_SUFFIX == release.CHECKSUM_SUFFIX == ".sha256"
    for text in VERSION_INPUTS:
        assert (parse_version(text) is not None) == bool(release.VERSION_RE.fullmatch(text)), text
