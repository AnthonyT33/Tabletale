import json
import os

import pytest
from process_vm_fakes import DONE, ORDER, Harness, stage
from processing_fakes import dump

FILE = "session_players.json"


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def campaign_file(h, count):
    path = h.campaign / "campaign.toml"
    previous = path.stat().st_mtime if path.exists() else None
    path.write_text(f'[party]\n"Zed" = "Z"\n[final]\nnum_table_speakers = {count}\n', encoding="utf-8")
    if previous is not None:
        os.utime(path, (previous + 10, previous + 10))


def rig(tmp_path, count=4, **kwargs):
    h = Harness(tmp_path, players=True, **kwargs)
    if count is not None:
        campaign_file(h, count)
    return h


def select(h, name):
    h.pick(name)
    return h.tick()


def number_file(h, name):
    return h.session_path(name) / FILE


def stored(h, name):
    return json.loads(number_file(h, name).read_text(encoding="utf-8"))


def save(h, name, players):
    dump(number_file(h, name), {"players": players})


def config_count(h, count):
    path = h.app_dir / "config.toml"
    path.write_text(path.read_text(encoding="utf-8").replace(
        "num_table_speakers = 3", f"num_table_speakers = {count}"), encoding="utf-8")


@pytest.mark.parametrize("campaign, config, saved, expected", [
    pytest.param(4, 3, None, "4", id="campaign"),
    pytest.param(4, 3, 5, "5", id="saved-for-the-session"),
    pytest.param(None, 3, None, "3", id="only-config"),
    pytest.param(0, 0, None, "", id="no-number"),
    pytest.param("unusable", 3, None, "", id="unusable-campaign-file"),
    pytest.param(25, 3, None, "25", id="a-large-campaign-number"),
])
def test_the_box_shows_the_number_in_effect_for_the_selected_session(tmp_path, campaign, config, saved, expected):
    h = rig(tmp_path, count=None)
    config_count(h, config)
    if campaign == "unusable":
        (h.campaign / "campaign.toml").write_text("[final", encoding="utf-8")
    elif campaign is not None:
        campaign_file(h, campaign)
    if saved is not None:
        save(h, "S3", saved)

    assert select(h, "S3").players == expected


def nothing_selected(h):
    h.tick()


def during_run(h):
    h.run("S3")


def while_recording(h):
    h.pick("S3")
    h.recording = True


def close_question(h):
    h.run("S3")
    h.vm.request_close()


def pick(name):
    return lambda h: h.pick(name)


def deleted_recording(h):
    path = h.session_path("S1") / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    dump(path, {**data, "raw_audio": "deleted"})
    h.pick("S1")


@pytest.mark.parametrize("prepare, tree, enabled, tip", [
    pytest.param(pick("S3"), True, True, "session_players_hint", id="new"),
    pytest.param(pick("S2"), True, True, "session_players_hint", id="partial"),
    pytest.param(pick("S1"), True, True, "session_players_hint", id="done"),
    pytest.param(pick("S7"), True, True, "session_players_hint", id="unended"),
    pytest.param(nothing_selected, False, False, "session_players_hint", id="nothing-selected"),
    pytest.param(during_run, True, False, "session_players_hint", id="during-a-run"),
    pytest.param(while_recording, True, False, "session_players_hint", id="while-recording"),
    pytest.param(close_question, True, False, "session_players_hint", id="close-question-open"),
    pytest.param(deleted_recording, True, False, "session_players_audio_removed", id="recording-deleted"),
])
def test_the_box_is_on_for_any_selected_session_only_while_idle_with_its_recording(
        tmp_path, prepare, tree, enabled, tip):
    h = rig(tmp_path, tree=tree)
    prepare(h)

    state = h.tick()

    assert state.players_enabled is enabled
    assert state.players_tip == message(tip)


def test_a_taken_number_is_saved_for_that_session_only_and_is_still_there_in_a_new_view_model(tmp_path):
    h = rig(tmp_path)
    from app.process_vm import ProcessViewModel
    before = (h.campaign / "campaign.toml").read_bytes()
    select(h, "S3")

    assert h.vm.set_players(" 6 ") is True

    assert stored(h, "S3") == {"players": 6}
    assert h.tick().players == "6"
    assert select(h, "S1").players == "4"
    assert not number_file(h, "S1").exists()
    assert (h.campaign / "campaign.toml").read_bytes() == before
    again = ProcessViewModel(h.settings_dir, h.make_runner, lambda: h.campaign, lambda: False,
                             players=h.make_players())
    again.tick(1.0)
    again.select_session(ORDER.index("S3"))
    assert again.tick(2.0).players == "6"
    assert again.set_players("19") is True
    assert stored(h, "S3") == {"players": 19}


def test_only_a_change_is_saved_and_returning_to_the_campaigns_number_keeps_it_saved(tmp_path):
    h = rig(tmp_path)
    select(h, "S3")

    assert h.vm.set_players("4") is True
    assert not number_file(h, "S3").exists()

    h.vm.set_players("5")
    h.tick()
    assert h.vm.set_players("4") is True
    assert stored(h, "S3") == {"players": 4}


@pytest.mark.parametrize("text", ["0", "20", "4.5", "abc", "-3", "\u0664"])
def test_refused_text_stays_in_the_box_with_a_notice_and_writes_nothing(tmp_path, text):
    h = rig(tmp_path)
    select(h, "S3")

    assert h.vm.set_players(text) is False

    state = h.tick()
    assert state.status == message("session_players_bad")
    assert state.players == text
    assert not number_file(h, "S3").exists()


def test_blank_text_or_another_selection_brings_back_the_number_in_effect_and_drops_the_notice(tmp_path):
    h = rig(tmp_path)
    select(h, "S3")
    h.vm.set_players("abc")
    h.tick()

    h.vm.set_players("")
    state = h.tick()
    assert state.players == "4"
    assert state.status != message("session_players_bad")

    h.vm.set_players("abc")
    h.tick()
    select(h, "S1")
    state = select(h, "S3")
    assert state.players == "4"
    assert state.status != message("session_players_bad")


def test_a_number_that_cannot_be_written_stays_in_the_box_with_a_notice_until_a_retry_saves_it(tmp_path):
    h = rig(tmp_path)
    select(h, "S3")
    number_file(h, "S3").mkdir()

    assert h.vm.set_players("6") is False
    state = h.tick()
    assert state.status == message("session_players_not_saved")
    assert state.players == "6"

    number_file(h, "S3").rmdir()
    assert h.vm.set_players("6") is True
    state = h.tick()
    assert stored(h, "S3") == {"players": 6}
    assert state.status != message("session_players_not_saved")


def test_a_change_to_the_campaigns_number_shows_on_the_next_tick_unless_the_session_has_its_own(tmp_path):
    h = rig(tmp_path)
    save(h, "S1", 5)
    assert select(h, "S3").players == "4"

    campaign_file(h, 6)

    assert h.tick().players == "6"
    assert select(h, "S1").players == "5"


@pytest.mark.parametrize("prepare", [during_run, while_recording], ids=["a-run", "a-recording"])
def test_a_number_offered_while_the_box_is_off_is_ignored(tmp_path, prepare):
    h = rig(tmp_path)
    prepare(h)
    h.tick()

    assert h.vm.set_players("6") is True

    assert not number_file(h, "S3").exists()


def last_run(h, name, players):
    work = h.session_path(name) / "work"
    work.mkdir(exist_ok=True)
    dump(work / "diarization.json", {"turns": [], "labels": ["A"], "requested": {
        "min": players, "max": players + 1, "source": "campaign", "players": players}})


def start_then_tick(h):
    h.pick("S1")
    h.vm.start()


def record_then_tick(h):
    h.pick("S1")
    h.recording = True


@pytest.mark.parametrize("name, ran_with, prepare, offered", [
    pytest.param("S1", 4, pick("S1"), True, id="done-and-changed"),
    pytest.param("S1", 5, pick("S1"), False, id="not-changed"),
    pytest.param("S2", 4, pick("S2"), False, id="partial-session"),
    pytest.param("S1", 4, start_then_tick, False, id="during-a-run"),
    pytest.param("S1", 4, record_then_tick, False, id="while-recording"),
])
def test_a_pending_resplit_is_offered_only_for_a_done_session_with_a_changed_number_while_idle(
        tmp_path, name, ran_with, prepare, offered):
    h = rig(tmp_path, resplit=True)
    save(h, name, 5)
    last_run(h, name, ran_with)
    prepare(h)
    h.tick()

    result = h.vm.open_pending_resplit()

    if offered:
        assert result is h.resplit_result
        assert h.resplit_calls[-1][0] == h.session_path(name)
    else:
        assert result is None
        assert h.resplit_calls == []


def voices(found, low, high, players):
    return {"type": "voices", "found": found, "min": low, "max": high, "notes": 0, "players": players}


@pytest.mark.parametrize("event, result_key, voices_key", [
    pytest.param(voices(4, 4, 5, 4), "session_players_result", "voices_in_range", id="live"),
    pytest.param(voices(5, 5, 6, 4), "session_players_result_dm", "voices_in_range", id="import"),
    pytest.param(voices(3, 0, 0, 0), None, "voices_no_count", id="no-number"),
])
def test_a_finished_run_names_the_players_it_used_before_the_voices_sentence(
        tmp_path, event, result_key, voices_key):
    h = Harness(tmp_path)
    h.run("S3")

    status = h.finish(stage("speakers", "started"), stage("speakers", "done"), event, DONE).status

    voices_text = message(voices_key, found=event["found"], low=event["min"], high=event["max"])
    assert voices_text in status
    present = [key for key in ("session_players_result", "session_players_result_dm")
               if message(key, players=event["players"]) in status]
    assert present == ([result_key] if result_key else [])
    if result_key:
        assert status.index(message(result_key, players=4)) < status.index(voices_text)
    else:
        assert message("session_players_result", players="X").split("X")[0] not in status


def test_a_resplit_result_line_does_not_mention_the_players(tmp_path):
    h = Harness(tmp_path, resplit=True)
    h.start_resplit("S1", 4)

    state = h.finish(voices(2, 4, 5, 4), DONE)

    assert state.status == message("resplit_done", session="S1", found=2, low=4, high=5)
