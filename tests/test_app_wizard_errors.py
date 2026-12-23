import builtins

import pytest
from diagnostics_fakes import PLAYER, SECRET, Errors, assert_clean
from wizard_fakes import (READ, SERVICE_USER, TOK, FakeAudioDeps, FakeFetcher, FakeHub, FakeInstaller,
                          FakeStore, Held, build_wizard, hub_for, settle)


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def raiser(exc):
    def fail(*args, **kwargs):
        raise exc
    return fail


class BrokenStore(FakeStore):
    """A FakeStore whose failures carry the sentinels in their message."""

    def get_password(self, service, username):
        if "get" in self.fail:
            raise RuntimeError(SECRET)
        return super().get_password(service, username)

    def set_password(self, service, username, password):
        if "set" in self.fail:
            raise RuntimeError(SECRET)
        super().set_password(service, username, password)


class CrashingHub(FakeHub):
    def whoami(self, token):
        raise RuntimeError(SECRET)


def installing(tmp_path, errors, *outcomes):
    rig = build_wizard(tmp_path, "one", "install", installer=FakeInstaller(list(outcomes)), on_error=errors)
    settle(rig.vm)
    rig.vm.start_install()
    return rig, settle(rig.vm)


def checked(tmp_path, errors, text=TOK, **kwargs):
    rig = build_wizard(tmp_path, on_error=errors, **kwargs)
    rig.vm.verify(text)
    return settle(rig.vm)


def downloaded(tmp_path, errors, **kwargs):
    kwargs.setdefault("store", FakeStore({SERVICE_USER: TOK}))
    rig = build_wizard(tmp_path, on_error=errors, **kwargs)
    rig.vm.start_download()
    return settle(rig.vm)


def install_raises(tmp_path, errors):
    _, state = installing(tmp_path, errors, RuntimeError(SECRET))
    return state.notice, msg("install_failed")


def uv_fails(tmp_path, errors):
    _, state = installing(tmp_path, errors, (2, SECRET))
    return state.notice, msg("install_failed")


def uv_fills_the_disk(tmp_path, errors):
    _, state = installing(tmp_path, errors, (1, "no space left on device " + SECRET))
    return state.notice, msg("install_disk")


def token_badly_formed(tmp_path, errors):
    return checked(tmp_path, errors, PLAYER).notice, msg("token_unknown")


def whoami_offline(tmp_path, errors):
    return checked(tmp_path, errors, hub=FakeHub("offline")).notice, msg("token_no_internet")


def env_token_offline(tmp_path, errors):
    rig = build_wizard(tmp_path, env={"HF_TOKEN": TOK}, hub=FakeHub("offline"), on_error=errors)
    rig.vm.use_env_token()
    return settle(rig.vm).notice, msg("token_no_internet")


def token_terms(tmp_path, errors):
    from core.hf_token import REPOS
    state = checked(tmp_path, errors, hub=hub_for("gated", "gated"))
    return state.notice, msg("token_terms", models=" and ".join(REPOS))


def token_not_stored(tmp_path, errors):
    return checked(tmp_path, errors, store=BrokenStore(fail={"set"})).notice, msg("token_store_failed")


def token_check_crashes(tmp_path, errors):
    return checked(tmp_path, errors, hub=CrashingHub(READ)).notice, msg("token_unexpected")


def download_fills_the_disk(tmp_path, errors):
    from core.hf_token import REPOS, HubError
    failure = HubError("disk")
    failure.__cause__ = OSError(28, SECRET)
    fetcher = FakeFetcher(fail={(REPOS[0], "config.yaml"): failure})
    return downloaded(tmp_path, errors, fetcher=fetcher).notice, msg("download_disk")


def download_raises_unexpectedly(tmp_path, errors):
    from core.hf_token import REPOS
    fetcher = FakeFetcher(fail={(REPOS[0], "config.yaml"): RuntimeError(SECRET)})
    return downloaded(tmp_path, errors, fetcher=fetcher).notice, msg("download_failed")


def download_without_a_readable_token(tmp_path, errors):
    rig = build_wizard(tmp_path, store=BrokenStore({SERVICE_USER: TOK}), on_error=errors)
    rig.store.fail.add("get")
    rig.vm.start_download()
    return settle(rig.vm).notice, msg("download_no_token")


def hardware_probe_raises(tmp_path, errors):
    rig = build_wizard(tmp_path, "one", "hardware", gpu=RuntimeError(SECRET), on_error=errors)
    return settle(rig.vm).hardware_lines, (msg("hw_probe_failed"),)


def device_listing_raises(tmp_path, errors):
    from core.devices import DeviceError
    audio = FakeAudioDeps(DeviceError("open_failed", SECRET, device=SECRET))
    rig = build_wizard(tmp_path, "one", "audio", audio=audio, on_error=errors)
    return settle(rig.vm).audio_notice, msg("audio_list_failed")


def starts(name):
    return lambda trace: trace[:1] == [name]


def empty(trace):
    return trace == []


@pytest.mark.parametrize("fail, kind, exit_code, trace_ok", [
    pytest.param(install_raises, "install_failed", None, starts("RuntimeError"), id="installer-raises"),
    pytest.param(uv_fails, "install_failed", 2, empty, id="uv-nonzero"),
    pytest.param(uv_fills_the_disk, "install_disk", 1, empty, id="uv-disk-full"),
    pytest.param(token_badly_formed, "token_unknown", None, empty, id="token-badly-formed"),
    pytest.param(whoami_offline, "token_no_internet", None, starts("core.hf_token.HubError"),
                 id="whoami-offline"),
    pytest.param(env_token_offline, "token_no_internet", None, starts("core.hf_token.HubError"),
                 id="env-token-offline"),
    pytest.param(token_terms, "token_terms", None, starts("core.hf_token.HubError"), id="terms-not-accepted"),
    pytest.param(token_not_stored, "token_store_failed", None, starts("RuntimeError"), id="store-refuses"),
    pytest.param(token_check_crashes, "token_unexpected", None, starts("RuntimeError"), id="job-raises"),
    pytest.param(download_fills_the_disk, "download_disk", None,
                 lambda trace: "OSError (errno 28)" in trace, id="download-disk-full"),
    pytest.param(download_raises_unexpectedly, "download_failed", None, starts("RuntimeError"),
                 id="download-raises"),
    pytest.param(download_without_a_readable_token, "download_no_token", None,
                 starts("core.hf_token.TokenStoreError"), id="store-unreadable"),
    pytest.param(hardware_probe_raises, "hw_probe_failed", None, lambda trace: trace != [],
                 id="hardware-probe"),
    pytest.param(device_listing_raises, "audio_list_failed", None, starts("core.devices.DeviceError"),
                 id="device-listing"),
])
def test_a_failed_wizard_job_is_recorded_once_with_its_cause_and_no_private_text(
        tmp_path, fail, kind, exit_code, trace_ok):
    errors = Errors()

    shown, expected = fail(tmp_path, errors)

    assert shown == expected
    assert [call[:3] for call in errors.calls] == [("wizard", kind, exit_code)]
    trace = errors.calls[0][3]
    assert trace_ok(trace), trace
    assert_clean(errors.calls)


def test_a_failure_on_the_worker_is_recorded_only_when_the_wizard_ticks_and_only_once(tmp_path):
    errors, held = Errors(), Held()
    rig = build_wizard(tmp_path, "one", "install", executor=held,
                       installer=FakeInstaller([RuntimeError(SECRET)]), on_error=errors)
    held.run()
    rig.vm.tick()
    rig.vm.start_install()
    held.run()
    assert errors.calls == []

    rig.vm.tick()
    assert [call[1] for call in errors.calls] == ["install_failed"]

    rig.vm.tick()
    rig.vm.tick()
    assert len(errors.calls) == 1


@pytest.mark.parametrize("first, second", [
    pytest.param(RuntimeError(SECRET), (2, SECRET), id="raise-then-exit-code"),
    pytest.param((2, SECRET), RuntimeError(SECRET), id="exit-code-then-raise"),
])
def test_a_retried_install_never_reports_the_previous_attempts_trace_or_code(tmp_path, first, second):
    errors = Errors()
    rig, _ = installing(tmp_path, errors, first, second, (0, ""))
    rig.vm.start_install()
    settle(rig.vm)

    assert len(errors.calls) == 2
    area, kind, exit_code, trace = errors.calls[1]
    assert (area, kind) == ("wizard", "install_failed")
    if isinstance(second, tuple):
        assert (exit_code, trace) == (2, [])
    else:
        assert (exit_code, trace[:1]) == (None, ["RuntimeError"])

    rig.vm.start_install()
    assert settle(rig.vm).next_enabled is True
    assert len(errors.calls) == 2


def open_error(kind):
    def fail(rig):
        from core.devices import DeviceError
        rig.audio.open_error = DeviceError(kind, SECRET, device=SECRET)
        rig.vm.start_test()
    return fail


def make_source_crashes(rig):
    rig.audio.make_error = RuntimeError(SECRET)
    rig.vm.start_test()


def stall(rig):
    rig.vm.start_test()
    rig.clock.now += 3.5


@pytest.mark.parametrize("fail, kind, first_line, notice", [
    pytest.param(open_error("open_failed"), "audio_open_failed", ["core.devices.DeviceError"],
                 ("audio_open_failed", {"device": SECRET}), id="device-will-not-open"),
    pytest.param(open_error("audio_missing"), "audio_test_failed", ["core.devices.DeviceError"],
                 ("audio_test_failed", {}), id="unmapped-device-kind"),
    pytest.param(make_source_crashes, "audio_test_failed", ["RuntimeError"],
                 ("audio_test_failed", {}), id="unexpected-exception"),
    pytest.param(stall, "audio_lost", [], ("audio_lost", {"device": "Headset Mic"}), id="stall"),
])
def test_a_failed_sound_test_is_recorded_once_under_the_message_the_page_shows(
        tmp_path, fail, kind, first_line, notice):
    errors = Errors()
    rig = build_wizard(tmp_path, "one", "audio", audio=FakeAudioDeps(), clock=100.0, on_error=errors)
    settle(rig.vm)

    fail(rig)
    for _ in range(3):
        state = rig.vm.tick()

    assert state.audio_notice == msg(notice[0], **notice[1])
    assert [call[:3] for call in errors.calls] == [("wizard", kind, None)]
    assert errors.calls[0][3][:1] == first_line
    assert_clean(errors.calls)


def blocked_data_folder(tmp_path, errors):
    blocker = tmp_path / "Anna"
    blocker.write_text("x", encoding="utf-8")
    rig = build_wizard(tmp_path, "one", "data_folder", on_error=errors)
    rig.vm.choose_folder(str(blocker / "Data"))
    rig.vm.go_next()
    return rig.vm.tick().notice, msg("data_folder_failed", path=blocker / "Data")


def kept_onedrive_folder(tmp_path, errors):
    blocker = tmp_path / "OneDrive"
    blocker.write_text("x", encoding="utf-8")
    rig = build_wizard(tmp_path, "one", "data_folder", on_error=errors)
    rig.vm.choose_folder(str(blocker / "Anna"))
    rig.vm.go_next()
    assert rig.vm.tick().modal == "onedrive"
    rig.vm.answer_onedrive(True)
    return rig.vm.tick().notice, msg("data_folder_failed", path=blocker / "Anna")


def unsaveable_settings(tmp_path):
    blocker = tmp_path / "Anna"
    blocker.write_text("x", encoding="utf-8")
    return blocker


def progress_on_an_ordinary_page(tmp_path, errors):
    settings = unsaveable_settings(tmp_path)
    rig = build_wizard(tmp_path, "one", "welcome", settings_dir=settings, on_error=errors)
    rig.vm.go_next()
    return rig.vm.tick().notice, msg("setup_save_failed", path=settings)


def progress_on_the_audio_page(tmp_path, errors):
    settings = unsaveable_settings(tmp_path)
    rig = build_wizard(tmp_path, "one", "audio", audio=FakeAudioDeps(), settings_dir=settings, on_error=errors)
    settle(rig.vm)
    rig.vm.go_next()
    return rig.vm.tick().notice, msg("setup_save_failed", path=settings)


def campaign_page(tmp_path, errors, **kwargs):
    rig = build_wizard(tmp_path, "one", "campaign", on_error=errors, **kwargs)
    rig.vm.set_campaign_name("Zelphira")
    rig.vm.set_player(0, PLAYER, "Dungeon Master")
    rig.vm.go_next()
    return rig.vm.tick()


def progress_on_the_campaign_page(tmp_path, errors):
    settings = unsaveable_settings(tmp_path)
    state = campaign_page(tmp_path, errors, settings_dir=settings)
    return state.notice, msg("setup_save_failed", path=settings)


def campaign_folder_blocked(tmp_path, errors):
    (tmp_path / "Data").write_text("x", encoding="utf-8")
    state = campaign_page(tmp_path, errors)
    return state.campaign_notice, msg("campaign_failed", path=tmp_path / "Data")


def players_file_blocked(tmp_path, errors):
    folder = tmp_path / "Data" / "Zelphira"
    (folder / "campaign.toml").mkdir(parents=True)
    state = campaign_page(tmp_path, errors)
    return state.campaign_notice, msg("players_save_failed", path=folder)


@pytest.mark.parametrize("fail, kind", [
    pytest.param(blocked_data_folder, "data_folder_failed", id="data-folder"),
    pytest.param(kept_onedrive_folder, "data_folder_failed", id="data-folder-kept-in-onedrive"),
    pytest.param(progress_on_an_ordinary_page, "setup_save_failed", id="progress-ordinary-page"),
    pytest.param(progress_on_the_audio_page, "setup_save_failed", id="progress-audio-page"),
    pytest.param(progress_on_the_campaign_page, "setup_save_failed", id="progress-campaign-page"),
    pytest.param(campaign_folder_blocked, "campaign_failed", id="campaign-folder"),
    pytest.param(players_file_blocked, "players_save_failed", id="players-file"),
])
def test_a_save_that_fails_is_recorded_with_the_system_error_and_no_path_or_name(tmp_path, fail, kind):
    errors = Errors()

    shown, expected = fail(tmp_path, errors)

    assert shown == expected
    assert [call[:3] for call in errors.calls] == [("wizard", kind, None)]
    error_type = errors.calls[0][3][0].split(" (")[0]
    assert issubclass(getattr(builtins, error_type), OSError)
    assert_clean(errors.calls)


@pytest.mark.parametrize("open_url, first_line", [
    pytest.param(raiser(RuntimeError(SECRET)), ["RuntimeError"], id="opener-raises"),
    pytest.param(lambda url: False, [], id="opener-says-no"),
])
def test_a_link_that_cannot_be_opened_is_recorded(tmp_path, open_url, first_line):
    errors = Errors()
    rig = build_wizard(tmp_path, "one", "hf_account", open_url=open_url, on_error=errors)

    rig.vm.open_link(0)

    state = rig.vm.tick()
    assert state.notice == msg("link_failed", url=state.links[0][1])
    assert [call[:3] for call in errors.calls] == [("wizard", "link_failed", None)]
    assert errors.calls[0][3][:1] == first_line
    assert_clean(errors.calls)


def successful_check_and_download(tmp_path, errors):
    assert checked(tmp_path, errors).next_enabled is True


def onedrive_question(tmp_path, errors):
    rig = build_wizard(tmp_path, "one", "data_folder", on_error=errors)
    rig.vm.choose_folder(str(tmp_path / "OneDrive" / "Data"))
    rig.vm.go_next()
    assert rig.vm.tick().modal == "onedrive"


def empty_campaign_name(tmp_path, errors):
    rig = build_wizard(tmp_path, "one", "campaign", on_error=errors)
    rig.vm.go_next()
    assert rig.vm.tick().campaign_notice == msg("campaign_empty")


def refused_player_list(tmp_path, errors):
    rig = build_wizard(tmp_path, "one", "campaign", on_error=errors)
    rig.vm.set_campaign_name("Strahd")
    rig.vm.add_player()
    rig.vm.set_player(0, "Quinn", "Dungeon Master")
    rig.vm.set_player(1, "Quinn", "Thorin")
    rig.vm.go_next()
    assert rig.vm.tick().campaign_notice == msg("players_duplicate", name="Quinn")


def empty_device_list(tmp_path, errors):
    from core.devices import DeviceList
    audio = FakeAudioDeps(DeviceList((), (), "", ""))
    rig = build_wizard(tmp_path, "one", "audio", audio=audio, on_error=errors)
    assert settle(rig.vm).audio_notice == f"{msg('audio_no_mic')} {msg('audio_no_output')}"


def gpu_probe_on_the_install_page(tmp_path, errors):
    rig = build_wizard(tmp_path, "one", "install", gpu=RuntimeError(SECRET), on_error=errors)
    assert settle(rig.vm).install_enabled is True


@pytest.mark.parametrize("act", [
    successful_check_and_download, onedrive_question, empty_campaign_name, refused_player_list,
    empty_device_list, gpu_probe_on_the_install_page,
])
def test_questions_form_checks_quiet_fallbacks_and_successes_record_nothing(tmp_path, act):
    errors = Errors()

    act(tmp_path, errors)

    assert errors.calls == []


class PlannedHub(FakeHub):
    def __init__(self, failures):
        super().__init__(READ)
        self.failures = failures

    def fetch_config(self, repo, token):
        if self.failures[repo] is not None:
            raise self.failures[repo]
        return "config.yaml"


@pytest.mark.parametrize("outcomes, result, deciding", [
    pytest.param(("offline", "gated"), "token_no_internet", 0, id="offline-then-gated"),
    pytest.param(("gated", "offline"), "token_no_internet", 1, id="gated-then-offline"),
    pytest.param(("gated", "unauthorized"), "token_unexpected", 1, id="gated-then-unauthorized"),
    pytest.param((None, None), "token_ok", None, id="both-ok"),
])
def test_check_token_reports_only_the_exception_that_decided_the_result(outcomes, result, deciding):
    from core.hf_token import REPOS, HubError, check_token
    failures = [None if outcome is None else HubError(outcome) for outcome in outcomes]
    seen = []

    answer = check_token(TOK, PlannedHub(dict(zip(REPOS, failures))), FakeStore(),
                         on_failure=lambda exc, exit_code=None: seen.append(exc))

    assert answer.kind == result
    assert seen == ([] if deciding is None else [failures[deciding]])
