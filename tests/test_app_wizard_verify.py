import logging
import string
from pathlib import Path

import pytest
from wizard_fakes import (FG, OLD, READ, SERVICE_USER, TOK, FakeFetcher, FakeHub, FakeStore, Held,
                          build_wizard, hub_for, settle)

import core.settings

SETTINGS_FILE = "settings.json"
OLD_MASK = "hf_…9999"
TOK_MASK = "hf_…1234"
BUTTONS = ("check_enabled", "download_enabled", "next_enabled", "back_enabled")


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def done(rig):
    return core.settings.load_settings(rig.settings_dir)["wizard_done"]


def raw(settings_dir):
    path = Path(settings_dir) / SETTINGS_FILE
    return path.read_bytes() if path.exists() else None


def buttons(state):
    return tuple(getattr(state, name) for name in BUTTONS)


def gtx_repos():
    from core.hf_token import REPOS
    from core.model_download import PYANNOTE_REPOS, WHISPER_REPOS
    return [*PYANNOTE_REPOS, WHISPER_REPOS["large-v3-turbo"], WHISPER_REPOS["small"]], REPOS


def stored(token):
    return FakeStore({SERVICE_USER: token})


@pytest.mark.parametrize("case", ["empty-store", "old-token-stored", "store-read-fails"])
def test_entering_the_page_shows_the_saved_token_mask_or_nothing_and_only_reads_the_store(tmp_path, case):
    store = {"empty-store": FakeStore(), "old-token-stored": stored(OLD),
             "store-read-fails": FakeStore(fail={"get"})}[case]
    rig = build_wizard(tmp_path, store=store)
    first = rig.vm.tick()
    rig.vm.tick()
    state = rig.vm.tick()
    assert state == first
    assert state.step == "verify_download"
    assert state.notice == ""
    assert state.busy is False
    assert state.token_ok is False
    assert state.next_enabled is False
    assert state.check_enabled is True
    assert state.progress is None
    if case == "old-token-stored":
        assert state.token_line == msg("token_saved", masked=OLD_MASK)
        assert state.download_enabled is True
        assert state.download_label == "Download"
    else:
        assert state.token_line == ""
        assert state.download_enabled is False
    assert store.log
    assert {call[0] for call in store.log} == {"get"}


def test_check_then_download_run_off_the_ui_thread_and_only_next_marks_the_page_done(tmp_path):
    held = Held()
    rig = build_wizard(tmp_path, executor=held, store=FakeStore(), hub=FakeHub(), fetcher=FakeFetcher())
    vm = rig.vm
    vm.verify(" " + TOK + "\n")
    state = vm.tick()
    assert len(held.queue) == 1
    assert state.busy is True
    assert state.token_line == msg("token_checking")
    assert buttons(state) == (False, False, False, False)
    assert rig.hub.calls == []
    assert rig.store.data == {}

    held.run()
    state = vm.tick()
    assert rig.store.data == {SERVICE_USER: TOK}
    assert state.token_ok is True
    assert state.token_line == msg("token_ok", masked=TOK_MASK)
    assert len(held.queue) == 1
    assert state.busy is True
    assert state.download_line == msg("download_preparing")
    assert state.progress == 0
    assert (state.check_enabled, state.download_enabled, state.next_enabled) == (False, False, False)
    assert rig.fetcher.calls == []

    held.run()
    state = vm.tick()
    assert state.download_line == msg("download_done")
    assert state.token_line == msg("token_ok", masked=TOK_MASK)
    assert state.progress == 100
    assert state.busy is False
    assert state.next_enabled is True
    assert state.check_enabled is True
    assert state.download_enabled is False
    assert {call[3] for call in rig.fetcher.fetches()} == {TOK}
    assert "verify_download" not in done(rig)

    vm.go_next()
    assert "verify_download" in done(rig)
    assert vm.tick().finished is True


def test_the_pasted_token_is_stripped_and_that_exact_text_is_checked_against_both_speaker_models(tmp_path):
    from core.hf_token import REPOS
    rig = build_wizard(tmp_path)
    rig.vm.verify(" " + TOK + "\n")
    settle(rig.vm)
    assert rig.hub.calls == [("whoami", TOK), ("fetch", REPOS[0], TOK), ("fetch", REPOS[1], TOK)]
    assert rig.store.data == {SERVICE_USER: TOK}


V3_CASES = [
    pytest.param("hello", "ok", "ok", READ, ("token_unknown", None), {}, id="not-a-token"),
    pytest.param(TOK, "ok", "gated", READ, ("token_terms", "S"), {}, id="second-model-gated"),
    pytest.param(TOK, "gated", "gated", READ, ("token_terms", "D and S"), {}, id="both-models-gated"),
    pytest.param(TOK, "gated", "gated", FG, ("token_fine_grained", None), {}, id="fine-grained-token"),
    pytest.param(TOK, "ok", "ok", "offline", ("token_no_internet", None), {}, id="whoami-offline"),
    pytest.param(TOK, "ok", "ok", "other", ("token_unexpected", None), {}, id="whoami-other"),
    pytest.param(TOK, "ok", "ok", READ, ("token_store_failed", None), {"fail": {"set"}},
                 id="store-set-raises"),
]


@pytest.mark.parametrize("pasted, d_out, s_out, whoami, expected, store_spec", V3_CASES)
def test_a_failed_check_shows_its_notice_and_fetches_stores_and_writes_nothing(
        tmp_path, pasted, d_out, s_out, whoami, expected, store_spec):
    from core.hf_token import REPOS
    key, models = expected
    fields = {"models": {"S": REPOS[1], "D and S": REPOS[0] + " and " + REPOS[1]}[models]} if models else {}
    store = FakeStore(**store_spec)
    rig = build_wizard(tmp_path, store=store, hub=hub_for(d_out, s_out, whoami))
    rig.vm.verify(pasted)
    state = settle(rig.vm)
    assert state.notice == msg(key, **fields)
    assert rig.fetcher.calls == []
    assert state.next_enabled is False
    assert state.token_ok is False
    assert state.download_enabled is False
    assert state.progress is None
    assert state.busy is False
    assert state.check_enabled is True
    assert store.data == {}
    assert done(rig) == []
    assert raw(rig.settings_dir) is None


def test_a_failed_check_after_a_finished_download_keeps_the_old_token_and_clears_downloaded(tmp_path):
    from core.hf_token import REPOS
    store = stored(OLD)
    rig = build_wizard(tmp_path, store=store, hub=hub_for("ok", "gated"))
    rig.vm.start_download()
    state = settle(rig.vm)
    assert state.download_line == msg("download_done")
    assert state.next_enabled is True
    calls_before = list(rig.fetcher.calls)

    rig.vm.verify(TOK)
    state = settle(rig.vm)
    assert state.notice == msg("token_terms", models=REPOS[1])
    assert rig.fetcher.calls == calls_before
    assert store.data == {SERVICE_USER: OLD}
    assert state.token_line == msg("token_saved", masked=OLD_MASK)
    assert state.token_ok is False
    assert state.next_enabled is False
    assert state.download_enabled is True
    assert state.progress is None


def test_progress_counts_finished_files_in_bytes_and_the_percentage_rounds_down(tmp_path):
    held = Held()
    repos, (d, s) = gtx_repos()
    big = 1_040_000
    fetcher = FakeFetcher(files={d: [("config.yaml", big)],
                                 s: [("config.yaml", big), ("pytorch_model.bin", big)]})
    rig = build_wizard(tmp_path, executor=held, store=stored(OLD), fetcher=fetcher)
    seen = []
    fetcher.during_fetch = lambda repo, name: (
        seen.append(rig.vm.tick()) if (repo, name) == (s, "pytorch_model.bin") else None)
    rig.vm.start_download()
    assert fetcher.calls == []
    held.run()
    assert len(seen) == 1
    state = seen[0]
    assert state.progress == 66
    assert state.download_line == msg(
        "download_progress", models="Whisper large-v3-turbo, Whisper small and pyannote", done_mb=2, total_mb=3)
    assert state.busy is True
    assert buttons(state) == (False, False, False, False)
    final = rig.vm.tick()
    assert final.progress == 100
    assert final.download_line == msg("download_done")


def test_the_page_says_which_models_it_downloads_before_any_hardware_check(tmp_path):
    rig = build_wizard(tmp_path)
    rig.vm.tick()
    state = rig.vm.tick()
    assert state.step == "verify_download"
    assert msg("ai_models_tested") in state.body
    assert "Whisper" in state.body
    assert "pyannote" in state.body
    assert rig.probes.gpu_calls == 0


@pytest.mark.parametrize("facts, models", [
    pytest.param({}, "Whisper large-v3-turbo, Whisper small and pyannote", id="gtx"),
    pytest.param(dict(gpu=None, cores=8, ram=16384), "Whisper medium and pyannote", id="no-gpu"),
])
def test_the_progress_line_names_the_models_this_pc_is_fetching(tmp_path, facts, models):
    _, (d, s) = gtx_repos()
    big = 1_040_000
    fetcher = FakeFetcher(files={d: [("config.yaml", big)],
                                 s: [("config.yaml", big), ("pytorch_model.bin", big)]})
    held = Held()
    rig = build_wizard(tmp_path, executor=held, store=stored(OLD), fetcher=fetcher, **facts)
    lines = []
    fetcher.during_fetch = lambda repo, name: (
        lines.append(rig.vm.tick().download_line) if (repo, name) == (s, "pytorch_model.bin") else None)

    rig.vm.start_download()
    held.run()

    # Spelled out: formatting the template here would ignore `models` if the template lacked it.
    assert lines == [f"Downloading {models}: 2 of 3 MB. You can keep using your PC."]
    assert rig.probes.gpu_calls == 1


@pytest.mark.parametrize("kind, key", [
    ("offline", "download_offline"),
    ("disk", "download_disk"),
    ("gated", "download_refused"),
    ("other", "download_failed"),
])
def test_a_failed_download_names_the_problem_and_try_again_carries_on_with_every_file(
        tmp_path, kind, key):
    from core.hf_token import HubError
    repos, (d, s) = gtx_repos()
    fetcher = FakeFetcher(fail={(s, "config.yaml"): HubError(kind)})
    rig = build_wizard(tmp_path, store=stored(OLD), fetcher=fetcher)
    done_before, raw_before = done(rig), raw(rig.settings_dir)
    rig.vm.start_download()
    state = settle(rig.vm)
    assert state.notice == msg(key)
    assert state.download_label == "Try again"
    assert state.download_enabled is True
    assert state.next_enabled is False
    assert state.progress is None
    assert state.busy is False
    assert done(rig) == done_before
    assert raw(rig.settings_dir) == raw_before

    first_run = len(fetcher.calls)
    rig.vm.start_download()
    state = settle(rig.vm)
    cache = rig.env["PYANNOTE_CACHE"]
    names = ["config.yaml"] * 3 + ["config.json"] * 2
    caches = [cache] * 3 + [None] * 2
    retried = [call for call in fetcher.calls[first_run:] if call[0] == "fetch"]
    assert retried == [("fetch", repo, name, OLD, where)
                       for repo, name, where in zip(repos, names, caches)]
    assert state.download_line == msg("download_done")
    assert state.next_enabled is True
    assert state.progress == 100


@pytest.mark.parametrize("case", ["a-stored-token", "b-probe-raises", "c-store-emptied",
                                  "c-store-unreadable", "d-empty-store"])
def test_the_download_uses_the_stored_token_and_the_models_the_hardware_needs(tmp_path, case):
    from core.model_download import WHISPER_REPOS
    held = Held()
    if case == "a-stored-token":
        rig = build_wizard(tmp_path, store=stored(OLD))
        rig.vm.start_download()
        settle(rig.vm)
        repos, _ = gtx_repos()
        assert [call[1] for call in rig.fetcher.fetches()] == repos
        assert {call[2] for call in rig.fetcher.listings()} == {OLD}
        assert {call[3] for call in rig.fetcher.fetches()} == {OLD}
    elif case == "b-probe-raises":
        from core.hf_token import REPOS
        rig = build_wizard(tmp_path, store=stored(OLD), gpu=RuntimeError("nvidia-smi exploded"),
                           cores=8, ram=16384)
        rig.vm.start_download()
        state = settle(rig.vm)
        assert [call[1] for call in rig.fetcher.fetches()] == [
            *REPOS, "pyannote/wespeaker-voxceleb-resnet34-LM", WHISPER_REPOS["medium"]]
        assert state.download_line == msg("download_done")
    elif case.startswith("c-"):
        rig = build_wizard(tmp_path, executor=held, store=FakeStore())
        rig.vm.verify(TOK)
        held.run()
        assert rig.vm.tick().token_ok is True
        if case == "c-store-emptied":
            rig.store.data.clear()
        else:
            rig.store.fail.add("get")
        held.run()
        state = rig.vm.tick()
        assert state.notice == msg("download_no_token")
        assert rig.fetcher.calls == []
        assert state.next_enabled is False
        assert state.busy is False
    else:
        rig = build_wizard(tmp_path, executor=held, store=FakeStore())
        rig.vm.start_download()
        assert held.queue == []
        assert rig.vm.tick().download_enabled is False
        assert rig.fetcher.calls == []


def test_verify_and_download_do_nothing_on_other_pages_or_while_a_job_is_running(tmp_path):
    held = Held()
    rig = build_wizard(tmp_path, "all", None, executor=held, store=stored(OLD))
    assert rig.vm.tick().step == "welcome"
    rig.vm.verify(TOK)
    rig.vm.start_download()
    assert held.queue == []
    assert rig.hub.calls == []
    assert rig.fetcher.calls == []
    assert rig.store.data == {SERVICE_USER: OLD}

    busy = build_wizard(tmp_path / "second", executor=held, store=stored(OLD))
    busy.vm.verify(TOK)
    assert len(held.queue) == 1
    busy.vm.verify(TOK)
    busy.vm.start_download()
    assert len(held.queue) == 1
    held.run()
    assert [call for call in busy.hub.calls if call[0] == "whoami"] == [("whoami", TOK)]


def test_a_finished_download_survives_going_back_and_forward_and_the_page_shows_no_notice(tmp_path):
    rig = build_wizard(tmp_path, "all", None)
    for _ in range(10):
        if rig.vm.tick().step == "verify_download":
            break
        if rig.vm.tick().step == "install":
            rig.vm.start_install()
            settle(rig.vm)
        rig.vm.go_next()
    assert rig.vm.tick().step == "verify_download"
    rig.vm.verify(TOK)
    assert settle(rig.vm).next_enabled is True

    rig.vm.go_back()
    assert rig.vm.tick().step == "create_token"
    rig.vm.go_next()
    state = rig.vm.tick()
    assert state.step == "verify_download"
    assert state.notice == ""
    assert state.download_line == msg("download_done")
    assert state.progress == 100
    assert state.next_enabled is True


def test_next_before_a_finished_download_writes_nothing_and_keeps_the_page(tmp_path):
    rig = build_wizard(tmp_path, store=stored(OLD))
    before = raw(rig.settings_dir)
    rig.vm.go_next()
    state = rig.vm.tick()
    assert state.step == "verify_download"
    assert state.finished is False
    assert raw(rig.settings_dir) == before
    assert done(rig) == []


def test_a_failed_progress_save_after_a_download_shows_the_notice_and_does_not_advance(tmp_path):
    blocker = tmp_path / "settings_is_a_file"
    blocker.write_text("not a folder", encoding="utf-8")
    rig = build_wizard(tmp_path, store=stored(OLD), settings_dir=blocker)
    rig.vm.start_download()
    state = settle(rig.vm)
    assert state.next_enabled is True
    rig.vm.go_next()
    state = rig.vm.tick()
    assert state.notice == msg("setup_save_failed", path=blocker)
    assert state.step == "verify_download"
    assert state.finished is False


def _scenario(tmp_path, case):
    if case == "v2-full-flow":
        return build_wizard(tmp_path, executor=Held()), TOK, True
    if case == "v3-terms":
        return build_wizard(tmp_path, hub=hub_for("ok", "gated")), TOK, False
    if case == "v3-store-failed":
        return build_wizard(tmp_path, store=FakeStore(fail={"set"})), TOK, False
    from core.hf_token import HubError, REPOS
    fetcher = FakeFetcher(fail={(REPOS[1], "config.yaml"): HubError("offline")})
    return build_wizard(tmp_path, fetcher=fetcher), TOK, False


@pytest.mark.parametrize("case", ["v2-full-flow", "v3-terms", "v3-store-failed", "v6-offline"])
def test_the_token_never_appears_in_the_view_model_its_states_the_log_the_output_or_any_file(
        tmp_path, caplog, capsys, case):
    caplog.set_level(logging.DEBUG)
    rig, pasted, finish = _scenario(tmp_path, case)
    states = [rig.vm.tick()]
    rig.vm.verify(pasted)
    for _ in range(10):
        if isinstance(rig.executor, Held):
            rig.executor.run()
        states.append(rig.vm.tick())
        if not states[-1].busy:
            break
    assert states[-1].busy is False
    if finish:
        assert states[-1].next_enabled is True
        rig.vm.go_next()
        states.append(rig.vm.tick())
        assert states[-1].finished is True
    captured = capsys.readouterr()
    assert "SENTINEL" not in repr(vars(rig.vm))
    for state in states:
        assert "SENTINEL" not in repr(state)
    assert "SENTINEL" not in caplog.text
    assert "SENTINEL" not in captured.out + captured.err
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert b"SENTINEL" not in path.read_bytes(), path


NEW_KEYS = {
    "token_checking": set(), "token_saved": {"masked"}, "download_preparing": set(),
    "download_progress": {"models", "done_mb", "total_mb"}, "download_done": set(), "download_offline": set(),
    "download_disk": set(), "download_refused": set(), "download_failed": set(),
    "download_no_token": set(),
}


def test_the_verify_page_messages_format_with_exactly_their_placeholders_and_name_no_assistant():
    from app.messages import MESSAGES, WIZARD_PAGES
    from app.wizard_vm import PAGES
    assert PAGES == ("welcome", "data_folder", "hardware", "install", "hf_account", "model_terms",
                     "create_token", "verify_download", "audio", "campaign")
    texts = list(MESSAGES.values())
    for key, fields in NEW_KEYS.items():
        text = MESSAGES[key]
        found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
        assert found == fields, key
        rendered = text.format(**{name: "7" for name in fields})
        assert "{" not in rendered and "}" not in rendered, key
    for page in PAGES:
        title, body = WIZARD_PAGES[page]
        assert title.strip() and body.strip(), page
        texts += [title, body]
    assert not [t for t in texts if "claude" in t.casefold() or "hf_SENTINEL" in t]
