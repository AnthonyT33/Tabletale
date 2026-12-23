import json

import pytest
from update_fakes import (BODY, INSTALLER, SIZE, FakeClient, RecordingLaunch, UpdateRig, api_release, pending_path,
                          raising_submit, read_pending)

SETTINGS_FILE = "settings.json"


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def skipped(rig):
    from core.settings import load_settings
    return load_settings(rig.settings_dir)["update_skipped"]


def settings_bytes(rig):
    path = rig.settings_dir / SETTINGS_FILE
    return path.read_bytes() if path.exists() else None


def final_installer(rig):
    return rig.download_dir / "Tabletale-Setup-0.2.0.exe"


def test_the_offer_opens_only_when_the_check_is_done_the_release_is_newer_the_app_is_idle_and_only_once(tmp_path):
    rig = UpdateRig(tmp_path / "a")
    rig.vm.start()
    assert rig.vm.tick(True) is None

    rig.submit.complete(0)
    assert rig.vm.tick(False) is None
    state = rig.vm.tick(True)
    assert state.kind == "offer"
    assert rig.vm.tick(True) is None
    assert rig.vm.tick(False) is None

    failed = UpdateRig(tmp_path / "b", submit=raising_submit())
    failed.vm.start()
    failed.submit.complete(0)
    assert failed.vm.tick(True) is None
    assert failed.vm.tick(True) is None
    assert not failed.message()

    for version in ("0.1.0", "0.0.9"):
        same = UpdateRig(tmp_path / ("c" + version), release_version=version)
        assert same.checked() is None


def test_the_offer_carries_the_versions_and_the_notes_verbatim_with_no_progress(tmp_path):
    state = UpdateRig(tmp_path).offered()
    assert state.version == "0.2.0"
    assert state.current == "0.1.0"
    assert state.notes == BODY
    assert "<b>x</b>" in state.notes
    assert state.progress is None


def test_remind_me_later_stores_nothing_downloads_nothing_and_never_offers_again_in_this_run(tmp_path):
    rig = UpdateRig(tmp_path)
    rig.offered()
    before = settings_bytes(rig)

    rig.vm.answer("later")

    assert settings_bytes(rig) == before
    assert rig.client.kinds() == ["get_json"]
    assert len(rig.submit.calls) == 1
    assert rig.launch.calls == []
    for _ in range(3):
        assert rig.vm.tick(True) is None


def test_skip_writes_the_version_so_the_next_start_is_silent_until_a_newer_release_appears(tmp_path):
    rig = UpdateRig(tmp_path)
    rig.offered()

    rig.vm.answer("skip")

    assert skipped(rig) == "0.2.0"
    assert rig.client.kinds() == ["get_json"]

    rig.fresh()
    assert rig.checked() is None

    rig.fresh(FakeClient(release_version="0.3.0"))
    state = rig.checked()
    assert state.kind == "offer" and state.version == "0.3.0"
    assert skipped(rig) == "0.2.0"


def test_update_while_the_app_is_busy_fails_with_the_busy_message_and_starts_no_download(tmp_path):
    rig = UpdateRig(tmp_path)
    rig.offered()
    assert rig.vm.tick(False) is None

    rig.vm.answer("update")

    state = rig.vm.state()
    assert state.kind == "failed"
    assert state.message == message("update_busy")
    assert state.close_app is False
    assert len(rig.submit.calls) == 1
    assert rig.client.kinds() == ["get_json"]
    assert rig.launch.calls == []
    assert not pending_path(rig.settings_dir).exists()


def test_update_when_idle_downloads_with_rising_progress_then_launches_once_and_asks_the_app_to_close(tmp_path):
    seen = []
    rig = UpdateRig(tmp_path)
    rig.client.after_chunk = lambda n: seen.append(rig.vm.state().progress)
    rig.offered()

    rig.vm.answer("update")
    assert rig.vm.state().kind == "downloading"
    assert rig.vm.state().close_app is False
    assert rig.launch.calls == []

    rig.submit.complete()

    from core.update_install import installer_argv
    assert seen == sorted(seen) and seen[-1] == 1.0 and seen[0] < 1.0
    assert final_installer(rig).read_bytes() == INSTALLER
    assert rig.launch.calls == [installer_argv(final_installer(rig))]
    assert read_pending(rig.settings_dir) == {"version": "0.2.0", "from_version": "0.1.0", "notes": BODY}
    state = rig.vm.state()
    assert state.kind == "handover"
    assert state.close_app is True
    assert skipped(rig) is None


def failing_client(kind):
    from core.update_check import UpdateError
    if kind == "mismatch":
        from update_fakes import checksum_line
        return FakeClient(checksum=checksum_line(b"other bytes"))
    return FakeClient(bytes_error=UpdateError(kind))


@pytest.mark.parametrize("kind, key", [("offline", "update_offline"), ("server", "update_server"),
                                       ("mismatch", "update_mismatch"), ("disk", "update_disk")])
def test_a_failed_download_shows_its_own_message_keeps_the_app_open_and_never_launches(tmp_path, kind, key):
    rig = UpdateRig(tmp_path, client=failing_client(kind))
    rig.offered()
    rig.vm.answer("update")

    rig.submit.complete()

    state = rig.vm.state()
    assert state.kind == "failed"
    assert state.message == message(key)
    assert state.close_app is False
    assert rig.launch.calls == []
    assert not pending_path(rig.settings_dir).exists()
    assert skipped(rig) is None
    assert not final_installer(rig).exists()


def test_an_installer_that_cannot_start_shows_the_launch_message_and_leaves_no_pending_file(tmp_path):
    rig = UpdateRig(tmp_path, launch=RecordingLaunch(error=OSError("blocked")))
    rig.offered()
    rig.vm.answer("update")

    rig.submit.complete()

    state = rig.vm.state()
    assert state.kind == "failed"
    assert state.message == message("update_launch_failed")
    assert state.close_app is False
    assert len(rig.launch.calls) == 1
    assert not pending_path(rig.settings_dir).exists()
    assert skipped(rig) is None


def test_cancel_during_the_download_leaves_nothing_behind_and_closes_without_a_message(tmp_path):
    rig = UpdateRig(tmp_path)
    rig.client.before_chunk = lambda n: rig.vm.cancel() if n == 2 else None
    rig.offered()
    rig.vm.answer("update")

    rig.submit.complete()

    state = rig.vm.state()
    assert getattr(state, "kind", None) not in ("failed", "handover")
    assert getattr(state, "close_app", False) is False
    assert not getattr(state, "message", "")
    assert not rig.download_dir.exists() or list(rig.download_dir.iterdir()) == []
    assert settings_bytes(rig) is None
    assert rig.launch.calls == []
    assert not pending_path(rig.settings_dir).exists()


def test_after_a_finished_update_the_changelog_comes_first_and_dismissing_it_removes_the_pending_state(tmp_path):
    rig = UpdateRig(tmp_path, app_version="0.2.0", release_version="0.3.0", pending={})
    rig.download_dir.mkdir(parents=True)
    (rig.download_dir / "Tabletale-Setup-0.2.0.exe").write_bytes(b"x")

    state = rig.checked()

    assert state.kind == "changelog"
    assert state.version == "0.2.0"
    assert state.notes == BODY
    rig.vm.dismiss()
    assert not pending_path(rig.settings_dir).exists()
    assert not rig.download_dir.exists()

    rig.fresh()
    after = rig.checked()
    assert after.kind == "offer" and after.version == "0.3.0"


def test_a_changelog_without_notes_shows_the_no_notes_line(tmp_path):
    rig = UpdateRig(tmp_path, app_version="0.2.0", pending={"notes": ""})
    state = rig.checked()
    assert state.kind == "changelog"
    assert state.notes == message("update_no_notes")


def test_an_update_that_did_not_finish_names_both_versions_and_dismissing_it_removes_the_pending_state(tmp_path):
    rig = UpdateRig(tmp_path, release_version="0.2.0", pending={})

    state = rig.checked()

    assert state.kind == "unfinished"
    assert state.version == "0.2.0"
    assert state.current == "0.1.0"
    rig.vm.dismiss()
    assert not pending_path(rig.settings_dir).exists()


def test_a_dev_checkout_never_checks_and_never_touches_a_pending_file(tmp_path):
    rig = UpdateRig(tmp_path, platform="linux", pending={})

    rig.vm.start()

    assert rig.submit.calls == []
    assert rig.client.calls == []
    assert pending_path(rig.settings_dir).is_file()
    for idle in (True, False, True):
        assert rig.vm.tick(idle) is None
    assert rig.client.calls == []
    assert pending_path(rig.settings_dir).is_file()


def test_the_download_text_goes_from_starting_to_x_of_y_megabytes_taken_from_the_release_size(tmp_path):
    states = []
    rig = UpdateRig(tmp_path, client=FakeClient(total=None))
    rig.client.after_chunk = lambda n: states.append(rig.vm.state())
    rig.offered()

    rig.vm.answer("update")
    before = rig.vm.state()
    assert (before.kind, before.progress) == ("downloading", None)
    assert before.message == message("update_starting")

    rig.submit.complete()

    assert SIZE == 1572864 and len(states) == 3
    for state, received, fraction in zip(states, ("0.5", "1.0", "1.5"), (1 / 3, 2 / 3, 1.0)):
        assert state.kind == "downloading"
        assert state.progress == pytest.approx(fraction)
        assert state.message == message("update_progress", received=received, total="1.5")
    assert states[2].progress == 1.0


def test_a_cancel_that_lands_as_the_download_finishes_neither_launches_nor_keeps_the_installer(tmp_path):
    rig = UpdateRig(tmp_path)
    rig.client.after_chunk = lambda n: rig.vm.cancel() if n == 3 else None
    rig.offered()
    rig.vm.answer("update")

    rig.submit.complete()

    state = rig.vm.state()
    assert getattr(state, "kind", None) not in ("failed", "handover")
    assert getattr(state, "close_app", False) is False
    assert rig.launch.calls == []
    assert not final_installer(rig).exists()
    assert not rig.download_dir.exists() or list(rig.download_dir.iterdir()) == []
    assert not pending_path(rig.settings_dir).exists()
    assert settings_bytes(rig) is None


def test_an_installer_that_cannot_start_is_not_left_in_the_download_folder(tmp_path):
    rig = UpdateRig(tmp_path, launch=RecordingLaunch(error=OSError("blocked")))
    rig.offered()
    rig.vm.answer("update")

    rig.submit.complete()

    assert rig.vm.state().kind == "failed"
    assert len(rig.launch.calls) == 1
    assert not final_installer(rig).exists()
    assert not rig.download_dir.exists() or list(rig.download_dir.iterdir()) == []


def test_the_start_removes_a_stale_download_folder_when_no_update_notice_is_waiting(tmp_path):
    rig = UpdateRig(tmp_path)
    rig.download_dir.mkdir(parents=True)
    (rig.download_dir / "Tabletale-Setup-0.1.5.exe").write_bytes(b"x")
    (rig.download_dir / "Tabletale-Setup-0.2.0.exe.part").write_bytes(b"y")

    rig.vm.start()

    assert not rig.download_dir.exists()


@pytest.mark.parametrize("running", ["0.2.0", "0.1.0"])
def test_the_start_keeps_the_download_folder_while_a_changelog_or_unfinished_notice_waits_and_dismissing_clears_it(
        tmp_path, running):
    rig = UpdateRig(tmp_path, app_version=running, release_version="0.3.0", pending={})
    rig.download_dir.mkdir(parents=True)
    (rig.download_dir / "Tabletale-Setup-0.2.0.exe").write_bytes(b"x")

    state = rig.checked()

    assert state.kind in ("changelog", "unfinished")
    assert (rig.download_dir / "Tabletale-Setup-0.2.0.exe").is_file()
    rig.vm.dismiss()
    assert not rig.download_dir.exists()


def test_cancel_returns_true_when_it_takes_effect_during_the_download(tmp_path):
    results = []
    rig = UpdateRig(tmp_path)
    rig.client.before_chunk = lambda n: results.append(rig.vm.cancel()) if n == 2 else None
    rig.offered()
    rig.vm.answer("update")

    rig.submit.complete()

    assert results == [True]
    assert rig.launch.calls == []


def test_a_cancel_during_the_launch_is_refused_and_the_handover_goes_ahead_and_closes_the_app(tmp_path):
    results = []
    rig = UpdateRig(tmp_path)
    rig.launch.before = lambda argv: results.append(rig.vm.cancel())
    rig.offered()
    rig.vm.answer("update")

    rig.submit.complete()

    from core.update_install import installer_argv
    assert results == [False]
    assert rig.launch.calls == [installer_argv(final_installer(rig))]
    assert final_installer(rig).read_bytes() == INSTALLER
    assert read_pending(rig.settings_dir) == {"version": "0.2.0", "from_version": "0.1.0", "notes": BODY}
    state = rig.vm.state()
    assert state.kind == "handover"
    assert state.close_app is True


def test_a_cancel_at_the_start_of_the_handover_is_refused_and_the_installer_still_launches(tmp_path, monkeypatch):
    import app.update_vm
    results = []
    rig = UpdateRig(tmp_path)
    real = app.update_vm.hand_over

    def cancelling_hand_over(*args, **kwargs):
        results.append(rig.vm.cancel())
        return real(*args, **kwargs)

    monkeypatch.setattr(app.update_vm, "hand_over", cancelling_hand_over)
    rig.offered()
    rig.vm.answer("update")

    rig.submit.complete()

    assert results == [False]
    assert len(rig.launch.calls) == 1
    assert pending_path(rig.settings_dir).exists()
    state = rig.vm.state()
    assert state.kind == "handover"
    assert state.close_app is True


def test_a_cancel_after_the_handover_has_finished_is_refused_and_changes_nothing(tmp_path):
    rig = UpdateRig(tmp_path)
    rig.offered()
    rig.vm.answer("update")
    rig.submit.complete()

    assert rig.vm.cancel() is False

    state = rig.vm.state()
    assert state.kind == "handover"
    assert state.close_app is True
    assert len(rig.launch.calls) == 1
    assert pending_path(rig.settings_dir).exists()


def store(rig, **values):
    rig.settings_dir.mkdir(parents=True, exist_ok=True)
    (rig.settings_dir / SETTINGS_FILE).write_text(json.dumps(values), encoding="utf-8")


def put_installer_in_the_download_folder(rig):
    rig.download_dir.mkdir(parents=True)
    final_installer(rig).write_bytes(b"x")


def checked_by_hand(rig):
    assert rig.vm.check_now(True) is True
    rig.submit.complete()
    return rig.vm.state()


@pytest.mark.parametrize("case", ["no_request", "changelog_still_shown", "stale_download_removed"])
def test_with_the_startup_check_off_the_start_asks_nothing_but_still_does_the_rest(tmp_path, case):
    updated = case == "changelog_still_shown"
    rig = UpdateRig(tmp_path, app_version="0.2.0" if updated else "0.1.0", pending={} if updated else None)
    store(rig, startup_update_check=False)
    rig.fresh()
    if case == "stale_download_removed":
        put_installer_in_the_download_folder(rig)

    rig.vm.start()

    assert rig.submit.calls == []
    assert rig.client.calls == []
    if case == "no_request":
        assert rig.vm.tick(True) is None
    elif case == "changelog_still_shown":
        assert rig.vm.tick(True).kind == "changelog"
    else:
        assert not rig.download_dir.exists()


@pytest.mark.parametrize("stored", [{}, {"startup_update_check": None}, {"startup_update_check": "no"},
                                    {"startup_update_check": True}], ids=["missing", "null", "string", "true"])
def test_the_startup_check_stays_on_unless_the_stored_value_is_exactly_false(tmp_path, stored):
    rig = UpdateRig(tmp_path)
    store(rig, **stored)
    rig.fresh()

    assert rig.vm.startup_check_on() is True
    rig.vm.start()

    assert len(rig.submit.calls) == 1


def test_turning_the_startup_check_off_is_saved_for_the_next_start_and_can_be_turned_on_again(tmp_path):
    rig = UpdateRig(tmp_path)
    others = {"mic_device": "Headset Mic", "update_skipped": "0.1.5", "future_key": 7}
    store(rig, **others)
    rig.fresh()

    assert rig.vm.set_startup_check(False) is None

    on_disk = json.loads(settings_bytes(rig))
    assert on_disk["startup_update_check"] is False
    assert {key: on_disk.get(key) for key in others} == others
    assert rig.vm.startup_check_on() is False
    assert (rig.submit.calls, rig.client.calls) == ([], [])

    rig.fresh()
    assert rig.vm.startup_check_on() is False
    rig.vm.start()
    assert rig.submit.calls == []

    assert rig.vm.set_startup_check(True) is None
    assert rig.vm.startup_check_on() is True
    rig.fresh()
    rig.vm.start()
    assert len(rig.submit.calls) == 1


def test_a_switch_that_cannot_be_saved_keeps_its_old_value_and_says_why(tmp_path):
    rig = UpdateRig(tmp_path)
    rig.settings_dir.write_text("a file where the settings folder should be", encoding="utf-8")
    rig.fresh()

    assert rig.vm.set_startup_check(False) == message("update_startup_not_saved")

    assert rig.vm.startup_check_on() is True


def test_a_manual_check_shows_checking_at_once_then_the_offer_after_one_request(tmp_path):
    from core.update_check import LATEST_URL
    rig = UpdateRig(tmp_path)

    assert rig.vm.check_now(True) is True

    state = rig.vm.state()
    assert (state.kind, state.version, state.notes) == ("checking", "", "")
    assert rig.client.calls == []

    rig.submit.complete()

    state = rig.vm.state()
    assert (state.kind, state.version, state.current, state.notes) == ("offer", "0.2.0", "0.1.0", BODY)
    assert rig.client.calls == [("get_json", LATEST_URL)]


@pytest.mark.parametrize("stored", [{"update_skipped": "0.2.0"}, {"startup_update_check": False}],
                         ids=["skipped_release", "startup_check_off"])
def test_a_manual_check_offers_a_release_the_startup_check_would_keep_quiet_about(tmp_path, stored):
    rig = UpdateRig(tmp_path)
    store(rig, **stored)
    rig.fresh()
    rig.vm.start()

    state = checked_by_hand(rig)

    assert (state.kind, state.version) == ("offer", "0.2.0")
    rig.vm.answer("later")
    assert skipped(rig) == stored.get("update_skipped")


@pytest.mark.parametrize("released", ["0.1.0", "0.0.9"])
def test_a_manual_check_with_nothing_newer_says_up_to_date_and_can_be_repeated(tmp_path, released):
    rig = UpdateRig(tmp_path, release_version=released)

    state = checked_by_hand(rig)

    assert (state.kind, state.current) == ("up_to_date", "0.1.0")
    rig.vm.dismiss()
    assert rig.vm.state() is None
    assert rig.vm.check_now(True) is True
    assert rig.vm.state().kind == "checking"


def test_dismissing_up_to_date_leaves_a_waiting_changelog_and_its_download_folder_alone(tmp_path):
    rig = UpdateRig(tmp_path, app_version="0.2.0", pending={})
    put_installer_in_the_download_folder(rig)
    rig.vm.start()
    assert rig.vm.check_now(True) is True
    rig.submit.complete(0)
    rig.submit.complete(1)
    assert rig.vm.state().kind == "up_to_date"

    rig.vm.dismiss()

    assert pending_path(rig.settings_dir).is_file()
    assert final_installer(rig).is_file()
    assert rig.vm.tick(True).kind == "changelog"


def unusable_client(case):
    from core.update_check import UpdateError
    if case == "draft":
        return FakeClient(release={**api_release(), "draft": True})
    if case == "no_assets":
        return FakeClient(release={**api_release(), "assets": []})
    error = RuntimeError("boom") if case == "unexpected" else UpdateError(case)
    return FakeClient(json_error=error)


@pytest.mark.parametrize("case, key", [
    ("offline", "update_check_offline"), ("server", "update_check_server"), ("draft", "update_check_server"),
    ("no_assets", "update_check_server"), ("unexpected", "update_check_server")])
def test_a_check_that_cannot_read_a_release_says_why_and_can_be_repeated(tmp_path, case, key):
    rig = UpdateRig(tmp_path, client=unusable_client(case))

    state = checked_by_hand(rig)

    assert (state.kind, state.message) == ("check_failed", message(key))
    rig.vm.dismiss()
    assert rig.vm.state() is None
    assert rig.vm.check_now(True) is True


def test_the_result_of_a_cancelled_check_is_dropped_even_when_another_check_is_running(tmp_path):
    rig = UpdateRig(tmp_path / "a")
    assert rig.vm.check_now(True) is True
    assert rig.vm.cancel() is True
    assert rig.vm.state() is None

    assert rig.vm.check_now(True) is True
    rig.client.release = api_release("0.3.0")
    rig.submit.complete(0)
    assert rig.vm.state().kind == "checking"

    rig.client.release = api_release("0.4.0")
    rig.submit.complete(1)
    assert (rig.vm.state().kind, rig.vm.state().version) == ("offer", "0.4.0")

    alone = UpdateRig(tmp_path / "b")
    assert alone.vm.check_now(True) is True
    alone.vm.cancel()
    alone.submit.complete()
    assert alone.vm.state() is None
    assert alone.vm.tick(True) is None


@pytest.mark.parametrize("finish_order", [(1, 0), (0, 1)], ids=["startup_ends_last", "startup_ends_first"])
def test_a_manual_check_replaces_the_startup_offer_for_this_run(tmp_path, finish_order):
    rig = UpdateRig(tmp_path)
    rig.vm.start()
    if finish_order == (0, 1):
        rig.submit.complete(0)
    assert rig.vm.check_now(True) is True
    rig.submit.complete(1)
    assert rig.vm.state().kind == "offer"

    rig.vm.answer("later")
    if finish_order == (1, 0):
        rig.submit.complete(0)

    for _ in range(3):
        assert rig.vm.tick(True) is None


@pytest.mark.parametrize("case", ["not_idle", "downloading", "source_checkout", "after_failed_download"])
def test_a_manual_check_starts_only_on_an_idle_installed_app_with_nothing_else_showing(tmp_path, case):
    from core.update_check import UpdateError
    client = FakeClient(bytes_error=UpdateError("offline")) if case == "after_failed_download" else None
    rig = UpdateRig(tmp_path, client=client, platform="linux" if case == "source_checkout" else "win32")

    if case == "not_idle":
        assert rig.vm.available() is True
        assert rig.vm.check_now(False) is False
        assert (rig.submit.calls, rig.vm.state()) == ([], None)
    elif case == "source_checkout":
        assert rig.vm.available() is False
        assert rig.vm.check_now(True) is False
        assert (rig.submit.calls, rig.vm.state()) == ([], None)
        unversioned = UpdateRig(tmp_path / "unversioned")
        (unversioned.app_dir / "pyproject.toml").unlink()
        unversioned.fresh()
        assert unversioned.vm.available() is False
        assert unversioned.vm.check_now(True) is False
        assert unversioned.submit.calls == []
    elif case == "downloading":
        rig.offered()
        assert rig.vm.check_now(True) is False
        assert rig.vm.state().kind == "offer"
        rig.vm.answer("update")
        jobs = len(rig.submit.calls)
        assert rig.vm.check_now(True) is False
        assert (len(rig.submit.calls), rig.vm.state().kind) == (jobs, "downloading")
    else:
        rig.offered()
        rig.vm.answer("update")
        rig.submit.complete()
        jobs = len(rig.submit.calls)
        assert rig.vm.check_now(False) is False
        assert (len(rig.submit.calls), rig.vm.state().kind) == (jobs, "failed")
        assert rig.vm.check_now(True) is True
        assert (len(rig.submit.calls), rig.vm.state().kind) == (jobs + 1, "checking")


def test_an_offer_from_a_manual_check_can_be_installed_before_the_window_has_ever_ticked(tmp_path):
    rig = UpdateRig(tmp_path)
    assert checked_by_hand(rig).kind == "offer"

    rig.vm.answer("update")
    assert rig.vm.state().kind == "downloading"

    rig.submit.complete()

    assert rig.vm.state().kind == "handover"
    assert len(rig.launch.calls) == 1
