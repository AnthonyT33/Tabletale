import json

import pytest
from process_job_fakes import GTX1060, Job, terminal_events
from wizard_fakes import FakeStore, hub_for

from core.wizard import STEPS

NEW_KEY = ("Tabletale", "huggingface")
OLD_KEY = ("DnD Transcriber", "huggingface")
NEW_TOKEN = "hf_new1234"
OLD_TOKEN = "hf_old5678"


class ScopedStore(FakeStore):
    """A FakeStore where only the named (call, service) pairs raise, and the error text holds a token."""

    def __init__(self, data=None, fail=()):
        super().__init__(data)
        self.scoped = set(fail)

    def get_password(self, service, username):
        if ("get", service) in self.scoped:
            self.log.append(("get", service, username))
            raise RuntimeError(f"backend refused, token was {OLD_TOKEN}")
        return super().get_password(service, username)

    def delete_password(self, service, username):
        if ("delete", service) in self.scoped:
            self.log.append(("delete", service, username))
            raise RuntimeError(f"backend refused, token was {OLD_TOKEN}")
        return super().delete_password(service, username)


@pytest.mark.parametrize("data, expected", [
    pytest.param({NEW_KEY: NEW_TOKEN}, NEW_TOKEN, id="a-only-new"),
    pytest.param({OLD_KEY: OLD_TOKEN}, OLD_TOKEN, id="b-only-legacy"),
    pytest.param({NEW_KEY: NEW_TOKEN, OLD_KEY: OLD_TOKEN}, NEW_TOKEN, id="c-both-prefers-new"),
    pytest.param({}, None, id="d-neither"),
])
def test_read_token_prefers_the_new_entry_then_falls_back_to_the_legacy_one(data, expected):
    from core.hf_token import read_token
    assert read_token(FakeStore(data)) == expected


@pytest.mark.parametrize("data, failing", [
    pytest.param({NEW_KEY: NEW_TOKEN, OLD_KEY: OLD_TOKEN}, "Tabletale", id="e-new-get-raises"),
    pytest.param({OLD_KEY: OLD_TOKEN}, "DnD Transcriber", id="f-legacy-get-raises-after-empty-new"),
])
def test_read_token_reports_a_failing_keyring_without_the_token_or_skipping_to_the_other_entry(data, failing):
    from core.hf_token import TokenStoreError, read_token
    store = ScopedStore(data, fail=[("get", failing)])
    with pytest.raises(TokenStoreError) as caught:
        read_token(store)
    assert "hf_" not in str(caught.value)


@pytest.mark.parametrize("data", [
    pytest.param({NEW_KEY: NEW_TOKEN, OLD_KEY: OLD_TOKEN}, id="a-both-stored"),
    pytest.param({OLD_KEY: OLD_TOKEN}, id="b-only-legacy"),
    pytest.param({NEW_KEY: NEW_TOKEN}, id="only-new"),
])
def test_remove_token_clears_both_services_so_nothing_is_left_to_read(data):
    from core.hf_token import read_token, remove_token
    store = ScopedStore(data)
    remove_token(store)
    assert store.data == {}
    assert read_token(store) is None


@pytest.mark.parametrize("failing, key", [
    pytest.param("DnD Transcriber", OLD_KEY, id="c-legacy-delete-raises"),
    pytest.param("Tabletale", NEW_KEY, id="new-delete-raises"),
])
def test_remove_token_fails_without_the_token_text_when_one_services_token_cannot_be_deleted(failing, key):
    from core.hf_token import TokenStoreError, remove_token
    store = ScopedStore({NEW_KEY: NEW_TOKEN, OLD_KEY: OLD_TOKEN}, fail=[("delete", failing)])
    with pytest.raises(TokenStoreError) as caught:
        remove_token(store)
    assert "hf_" not in str(caught.value)
    assert key in store.data


def test_remove_token_with_nothing_stored_counts_as_removed_even_when_every_delete_raises():
    from core.hf_token import read_token, remove_token
    store = ScopedStore({}, fail=[("delete", "Tabletale"), ("delete", "DnD Transcriber")])
    remove_token(store)
    assert store.data == {}
    assert read_token(store) is None


def test_checking_a_new_token_writes_only_the_new_entry_and_leaves_the_legacy_one_alone():
    from core.hf_token import check_token
    store = FakeStore({OLD_KEY: OLD_TOKEN})

    assert check_token(NEW_TOKEN, hub_for(), store).kind == "token_ok"

    assert store.data == {NEW_KEY: NEW_TOKEN, OLD_KEY: OLD_TOKEN}
    assert [call for call in store.log if call[0] == "set"] == [("set", "Tabletale", "huggingface")]
    assert [call for call in store.log if call[0] == "delete"] == []
    assert [call for call in store.log if call[1] == "DnD Transcriber"] == []


@pytest.mark.parametrize("data, expected", [
    pytest.param({OLD_KEY: OLD_TOKEN}, False, id="legacy-token-only"),
    pytest.param({NEW_KEY: NEW_TOKEN}, False, id="new-token-only"),
    pytest.param({}, True, id="no-token-anywhere"),
])
def test_an_upgraded_user_with_every_step_done_and_only_the_legacy_token_is_not_sent_back_through_setup(
        tmp_path, data, expected):
    from app.wizard_vm import needs_wizard
    (tmp_path / "settings.json").write_text(json.dumps({"wizard_done": list(STEPS)}), encoding="utf-8")
    assert needs_wizard(tmp_path, FakeStore(data)) is expected


def test_processing_diarizes_with_the_legacy_token_when_it_is_the_only_one_stored(tmp_path):
    j = Job(tmp_path, token=None, config_token="", environ={}, gpu=GTX1060)
    j.store.data[OLD_KEY] = OLD_TOKEN
    try:
        assert j.run() == 0
        events = j.events()
    finally:
        j.close()
    assert {"type": "error", "kind": "no_token"} not in events
    assert terminal_events(events) == [{"type": "done"}]
    assert j.rig.engines.diarize_calls[0]["token"] == OLD_TOKEN
