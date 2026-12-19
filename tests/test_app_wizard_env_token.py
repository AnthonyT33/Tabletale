import logging
import string
from pathlib import Path

import pytest
from wizard_fakes import (FG, OLD, SERVICE_USER, TOK, FakeStore, Held, build_wizard, hub_for,
                          settle)

import core.settings

SETTINGS_FILE = "settings.json"
TOK_MASK = "hf_…1234"
OLD_MASK = "hf_…9999"
TOK2 = "hf_pastedtoken5678"
LEGACY = ("DnD Transcriber", "huggingface")


def msg(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def offer(masked=TOK_MASK):
    return msg("token_env_offer", masked=masked)


def done(rig):
    return core.settings.load_settings(rig.settings_dir)["wizard_done"]


def raw(settings_dir):
    path = Path(settings_dir) / SETTINGS_FILE
    return path.read_bytes() if path.exists() else None


def hub_calls_carrying(rig):
    return [call[-1] for call in rig.hub.calls]


@pytest.mark.parametrize("env, store_spec", [
    pytest.param({"HF_TOKEN": TOK + "\n"}, {}, id="a-hf-token-with-trailing-newline"),
    pytest.param({"HUGGING_FACE_HUB_TOKEN": TOK}, {}, id="b-hub-token-name"),
    pytest.param({"HF_TOKEN": TOK}, {"fail": {"get"}}, id="c-unreadable-keyring"),
])
def test_an_env_token_is_offered_masked_and_never_checked_or_stored_on_entry(tmp_path, env, store_spec):
    store = FakeStore(**store_spec)
    rig = build_wizard(tmp_path, env=env, store=store)
    rig.vm.tick()
    rig.vm.tick()
    state = rig.vm.tick()
    assert state.env_offer == offer()
    assert state.use_env_enabled is True
    assert state.check_enabled is True
    assert state.token_line == ""
    assert state.notice == ""
    assert state.download_enabled is False
    assert state.next_enabled is False
    assert state.busy is False
    assert rig.hub.calls == []
    assert rig.fetcher.calls == []
    assert store.log
    assert {call[0] for call in store.log} == {"get"}
    assert store.data == {}
    assert raw(rig.settings_dir) is None


@pytest.mark.parametrize("key", [pytest.param(SERVICE_USER, id="a-current-service"),
                                 pytest.param(LEGACY, id="b-legacy-service")])
def test_a_token_already_in_the_keyring_suppresses_the_offer(tmp_path, key):
    rig = build_wizard(tmp_path, env={"HF_TOKEN": TOK}, store=FakeStore({key: OLD}))
    state = rig.vm.tick()
    assert state.env_offer == ""
    assert state.use_env_enabled is False
    assert state.token_line == msg("token_saved", masked=OLD_MASK)
    assert rig.hub.calls == []


@pytest.mark.parametrize("env", [
    pytest.param({}, id="a-no-variables"),
    pytest.param({"HF_TOKEN": "  ", "HUGGING_FACE_HUB_TOKEN": ""}, id="b-both-blank"),
])
def test_no_usable_env_value_means_no_offer(tmp_path, env):
    state = build_wizard(tmp_path, env=env).vm.tick()
    assert state.env_offer == ""
    assert state.use_env_enabled is False
    assert state.check_enabled is True


def test_use_it_verifies_saves_then_downloads_exactly_like_a_paste(tmp_path):
    from core.hf_token import REPOS
    held = Held()
    rig = build_wizard(tmp_path, executor=held, env={"HF_TOKEN": TOK})
    vm = rig.vm
    assert vm.tick().use_env_enabled is True
    vm.use_env_token()
    state = vm.tick()
    assert len(held.queue) == 1
    assert state.busy is True
    assert state.token_line == msg("token_checking")
    assert (state.check_enabled, state.use_env_enabled, state.download_enabled,
            state.next_enabled, state.back_enabled) == (False,) * 5
    assert state.env_offer == offer()
    assert rig.hub.calls == []

    held.run()
    state = vm.tick()
    assert rig.hub.calls == [("whoami", TOK), ("fetch", REPOS[0], TOK), ("fetch", REPOS[1], TOK)]
    assert rig.store.data == {SERVICE_USER: TOK}
    assert state.token_ok is True
    assert state.token_line == msg("token_ok", masked=TOK_MASK)
    assert state.env_offer == ""
    assert state.use_env_enabled is False
    assert len(held.queue) == 1

    held.run()
    state = vm.tick()
    assert {call[3] for call in rig.fetcher.fetches()} == {TOK}
    assert state.download_line == msg("download_done")
    assert state.next_enabled is True
    assert "verify_download" not in done(rig)
    vm.go_next()
    assert "verify_download" in done(rig)


FAIL_CASES = [
    pytest.param("hello", {}, ("ok", "ok", None), "token_unknown", {}, id="not-a-token"),
    pytest.param(TOK, {}, ("ok", "gated", None), "token_terms", {"models": "S"},
                 id="second-model-gated"),
    pytest.param(TOK, {}, ("gated", "gated", FG), "token_fine_grained", {}, id="fine-grained"),
    pytest.param(TOK, {}, ("ok", "ok", "offline"), "token_no_internet", {}, id="whoami-offline"),
    pytest.param(TOK, {}, ("ok", "ok", "other"), "token_unexpected", {}, id="whoami-other"),
    pytest.param(TOK, {"fail": {"set"}}, ("ok", "ok", None), "token_store_failed", {},
                 id="store-set-raises"),
]


def failing_rig(tmp_path, token, store_spec, hub_spec):
    d_out, s_out, whoami = hub_spec
    hub = hub_for(d_out, s_out, whoami) if whoami is not None else hub_for(d_out, s_out)
    return build_wizard(tmp_path, env={"HF_TOKEN": token}, store=FakeStore(**store_spec), hub=hub)


@pytest.mark.parametrize("token, store_spec, hub_spec, key, fields", FAIL_CASES)
def test_a_failed_use_it_shows_the_paste_paths_message_and_withdraws_the_offer(
        tmp_path, token, store_spec, hub_spec, key, fields):
    from core.hf_token import REPOS
    fields = {"models": REPOS[1]} if fields else {}
    rig = failing_rig(tmp_path / "env", token, store_spec, hub_spec)
    assert rig.vm.tick().env_offer == offer("hf_…" if token == "hello" else TOK_MASK)
    rig.vm.use_env_token()
    state = settle(rig.vm)

    pasted = failing_rig(tmp_path / "paste", token, store_spec, hub_spec)
    pasted.vm.verify(token)
    assert state.notice == settle(pasted.vm).notice
    assert state.notice == msg(key, **fields)
    assert state.env_offer == ""
    assert state.use_env_enabled is False
    assert state.check_enabled is True
    assert state.token_ok is False
    assert rig.store.data == {}
    assert rig.fetcher.calls == []
    assert done(rig) == []


def test_a_failed_paste_leaves_the_offer_in_place(tmp_path):
    rig = build_wizard(tmp_path, env={"HF_TOKEN": TOK})
    rig.vm.verify("hello")
    state = settle(rig.vm)
    assert state.notice == msg("token_unknown")
    assert state.env_offer == offer()
    assert state.use_env_enabled is True


def test_check_verifies_the_pasted_text_and_never_the_env_token(tmp_path):
    rig = build_wizard(tmp_path, env={"HF_TOKEN": TOK})
    rig.vm.verify(TOK2)
    state = settle(rig.vm)
    assert hub_calls_carrying(rig) and set(hub_calls_carrying(rig)) == {TOK2}
    assert rig.store.data == {SERVICE_USER: TOK2}
    assert state.env_offer == ""


def test_coming_back_to_the_page_offers_the_env_token_again_after_a_failure(tmp_path):
    from core.wizard import STEPS
    seed = {"wizard_done": [s for s in STEPS if s not in ("create_token", "verify_download")]}
    rig = build_wizard(tmp_path, "first_run", None, env={"HF_TOKEN": TOK}, seed=seed,
                       hub=hub_for("ok", "gated"))
    vm = rig.vm
    assert vm.tick().step == "create_token"
    vm.go_next()
    assert vm.tick().step == "verify_download"
    vm.use_env_token()
    state = settle(vm)
    assert state.notice != ""
    assert state.env_offer == ""

    vm.go_back()
    assert vm.tick().step == "create_token"
    vm.go_next()
    state = vm.tick()
    assert state.step == "verify_download"
    assert state.env_offer == offer()
    assert state.use_env_enabled is True
    assert state.notice == ""


def _no_env(tmp_path):
    return build_wizard(tmp_path, env={})


def _stored_token(tmp_path):
    return build_wizard(tmp_path, env={"HF_TOKEN": TOK}, store=FakeStore({SERVICE_USER: OLD}))


def _other_page(tmp_path):
    return build_wizard(tmp_path, "one", "welcome", env={"HF_TOKEN": TOK})


@pytest.mark.parametrize("make", [
    pytest.param(_no_env, id="a-no-env-token"),
    pytest.param(_stored_token, id="b-keyring-has-a-token"),
    pytest.param(_other_page, id="e-not-the-verify-page"),
])
def test_use_it_does_nothing_without_a_live_offer_on_the_verify_page(tmp_path, make):
    rig = make(tmp_path)
    before = dict(rig.store.data)
    rig.vm.tick()
    rig.vm.use_env_token()
    state = settle(rig.vm)
    assert rig.hub.calls == []
    assert rig.fetcher.calls == []
    assert state.notice == ""
    assert state.busy is False
    assert rig.store.data == before


def test_pressing_use_it_twice_while_a_check_runs_queues_one_job(tmp_path):
    held = Held()
    rig = build_wizard(tmp_path, executor=held, env={"HF_TOKEN": TOK})
    rig.vm.tick()
    rig.vm.use_env_token()
    rig.vm.use_env_token()
    assert len(held.queue) == 1


def test_pressing_use_it_again_after_a_failure_does_not_check_again(tmp_path):
    rig = build_wizard(tmp_path, env={"HF_TOKEN": TOK}, hub=hub_for("ok", "gated"))
    rig.vm.tick()
    rig.vm.use_env_token()
    settle(rig.vm)
    calls = list(rig.hub.calls)
    assert calls
    rig.vm.use_env_token()
    settle(rig.vm)
    assert rig.hub.calls == calls


@pytest.mark.parametrize("flow", ["full-flow-to-finish", "terms-failure"])
def test_the_env_token_never_appears_in_state_logs_output_files_or_view_model_attributes(
        tmp_path, flow, caplog, capsys):
    held = Held()
    hub = hub_for("ok", "gated") if flow == "terms-failure" else None
    rig = build_wizard(tmp_path, executor=held, env={"HF_TOKEN": TOK}, hub=hub)
    vm = rig.vm
    states = []
    with caplog.at_level(logging.DEBUG):
        states.append(vm.tick())
        vm.use_env_token()
        for _ in range(3):
            states.append(vm.tick())
            held.run()
        states.append(vm.tick())
        if flow == "full-flow-to-finish":
            assert states[-1].next_enabled is True
            vm.go_next()
            states.append(vm.tick())
            assert states[-1].finished is True
        else:
            assert "SENTINEL" not in states[-1].notice
    captured = capsys.readouterr()
    for state in states:
        assert "SENTINEL" not in repr(state)
    assert "SENTINEL" not in caplog.text
    assert "SENTINEL" not in captured.out + captured.err
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert b"SENTINEL" not in path.read_bytes(), path
    from app.wizard_vm import WizardDeps
    for name, value in vars(vm).items():
        if isinstance(value, WizardDeps):
            continue
        assert "SENTINEL" not in repr(value), name
        if hasattr(value, "__dict__"):
            held_state = {k: v for k, v in vars(value).items() if not isinstance(v, WizardDeps)}
            assert "SENTINEL" not in repr(held_state), name


def test_the_offer_message_has_exactly_the_masked_placeholder_and_names_no_assistant():
    from app.messages import MESSAGES
    text = MESSAGES["token_env_offer"]
    found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
    assert found == {"masked"}
    rendered = text.format(masked="7")
    assert "{" not in rendered and "}" not in rendered
    assert not [n for n in ("claude", "chatgpt", "gemini", "copilot") if n in text.casefold()]
    assert "hf_SENTINEL" not in text
