import json
from pathlib import Path

import pytest

DEFAULTS = {"live_transcript": None, "wizard_done": [],
            "live_tier": None, "final_tier": None, "data_root": None, "mic_device": "",
            "speaker_device": "", "assistant": None, "update_skipped": None,
            "done_chime": False, "auto_process": False, "startup_update_check": True}
ABS = str(Path(__file__).resolve().parent / "dnd-data")


def test_settings_default_without_a_file_and_update_creates_the_folder_and_keeps_unknown_keys(
        tmp_path):
    from core.settings import load_settings, update_settings
    folder = tmp_path / "cfg" / "nested"
    assert load_settings(folder) == DEFAULTS
    assert not folder.exists()

    updated = update_settings(folder, live_transcript=True)
    assert updated == {**DEFAULTS, "live_transcript": True}
    on_disk = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    assert on_disk["live_transcript"] is True
    assert load_settings(folder) == updated

    future = tmp_path / "future"
    future.mkdir()
    (future / "settings.json").write_text('{"future_key": 7, "live_transcript": false}',
                                          encoding="utf-8")
    result = update_settings(future, mic_device="Headset Mic")
    on_disk = json.loads((future / "settings.json").read_text(encoding="utf-8"))
    assert on_disk["future_key"] == 7
    assert on_disk["live_transcript"] is False
    expected = {**DEFAULTS, "mic_device": "Headset Mic", "live_transcript": False}
    assert result == expected
    assert load_settings(future) == expected


def test_settings_reject_non_bool_and_unknown_changes_and_survive_hand_edited_files(tmp_path):
    from core.settings import load_settings, update_settings
    seeded = tmp_path / "seeded"
    seeded.mkdir()
    path = seeded / "settings.json"
    path.write_bytes(b'{"live_transcript": true, "mic_device": "Headset Mic"}')
    before = path.read_bytes()
    for changes in ({"live_transcript": "yes"}, {"live_transcript": 1}, {"typo": True}):
        with pytest.raises(ValueError):
            update_settings(seeded, **changes)
        assert path.read_bytes() == before, changes

    for index, raw in enumerate(('{"live_transcript": "true", "mic_device": 5}', "{", "[1]")):
        folder = tmp_path / f"edited{index}"
        folder.mkdir()
        (folder / "settings.json").write_text(raw, encoding="utf-8")
        assert load_settings(folder) == DEFAULTS, raw

    corrupt = tmp_path / "edited1"
    assert update_settings(corrupt, live_transcript=True)["live_transcript"] is True
    assert json.loads((corrupt / "settings.json").read_text(encoding="utf-8"))[
        "live_transcript"] is True


@pytest.mark.parametrize("explicit, gpu_present, expected", [
    (None, False, False), (None, True, True), (True, False, True), (False, True, False)])
def test_live_transcript_follows_an_explicit_choice_else_the_gpu_default(
        explicit, gpu_present, expected):
    from core.settings import live_transcript_enabled
    settings = {"live_transcript": explicit}
    assert live_transcript_enabled(settings, gpu_present) is expected


def test_new_settings_default_without_a_file_and_the_wizard_list_is_never_shared(tmp_path):
    from core.settings import load_settings
    first = load_settings(tmp_path)
    assert first == DEFAULTS
    first["wizard_done"].append("welcome")
    assert load_settings(tmp_path)["wizard_done"] == []


@pytest.mark.parametrize("key, raw, expected", [
    ("wizard_done", "welcome", []),
    ("wizard_done", [1], []),
    ("wizard_done", {"a": 1}, []),
    ("live_tier", "turbo", None),
    ("final_tier", 3, None),
    ("data_root", "rel/x", None),
    ("data_root", "", None),
    ("data_root", 5, None),
    ("wizard_done", ["welcome", "future"], ["welcome", "future"]),
    pytest.param("data_root", ABS, ABS, id="data_root-absolute"),
])
def test_hand_edited_wizard_settings_load_as_defaults_unless_valid(tmp_path, key, raw, expected):
    from core.settings import load_settings
    (tmp_path / "settings.json").write_text(json.dumps({key: raw}), encoding="utf-8")
    assert load_settings(tmp_path) == {**DEFAULTS, key: expected}


@pytest.mark.parametrize("key, value, valid", [
    ("wizard_done", "welcome", False),
    ("wizard_done", [1], False),
    ("wizard_done", {"a": 1}, False),
    ("live_tier", "turbo", False),
    ("final_tier", 3, False),
    ("data_root", "rel/x", False),
    ("data_root", "", False),
    ("data_root", 5, False),
    ("wizard_done", ["welcome", "future"], True),
    ("live_tier", "most_accurate", True),
    ("final_tier", None, True),
    pytest.param("data_root", ABS, True, id="data_root-absolute"),
])
def test_update_settings_rejects_invalid_wizard_values_untouched_and_round_trips_valid_ones(
        tmp_path, key, value, valid):
    from core.settings import load_settings, update_settings
    update_settings(tmp_path, live_transcript=True)
    path = tmp_path / "settings.json"
    before = path.read_bytes()
    if not valid:
        with pytest.raises(ValueError):
            update_settings(tmp_path, **{key: value})
        assert path.read_bytes() == before
        return
    assert update_settings(tmp_path, **{key: value})[key] == value
    assert load_settings(tmp_path)[key] == value
    assert load_settings(tmp_path)["live_transcript"] is True


@pytest.mark.parametrize("key", ["mic_device", "speaker_device"])
def test_the_device_names_default_to_empty_load_non_strings_as_empty_and_round_trip_any_string(
        tmp_path, key):
    from core.settings import load_settings, update_settings
    assert load_settings(tmp_path / "unset")[key] == ""

    for raw in (5, None, ["x"]):
        folder = tmp_path / f"edited-{type(raw).__name__}"
        folder.mkdir()
        (folder / "settings.json").write_text(json.dumps({key: raw}), encoding="utf-8")
        assert load_settings(folder) == {**DEFAULTS, key: ""}, raw

    update_settings(tmp_path, live_transcript=True)
    path = tmp_path / "settings.json"
    before = path.read_bytes()
    for bad in (5, None):
        with pytest.raises(ValueError):
            update_settings(tmp_path, **{key: bad})
        assert path.read_bytes() == before, bad

    for value in ("Headset Mic", ""):
        assert update_settings(tmp_path, **{key: value})[key] == value
        assert load_settings(tmp_path)[key] == value
    assert load_settings(tmp_path)["live_transcript"] is True


@pytest.mark.parametrize("raw, valid", [
    pytest.param("b", True, id="a-guide-id"),
    pytest.param(5, False, id="a-number"),
    pytest.param("", False, id="empty"),
    pytest.param(True, False, id="a-bool"),
    pytest.param([], False, id="a-list"),
])
def test_the_assistant_setting_defaults_to_none_round_trips_a_string_and_rejects_anything_else(
        tmp_path, raw, valid):
    from core.settings import load_settings, update_settings
    assert load_settings(tmp_path / "unset")["assistant"] is None

    update_settings(tmp_path, live_transcript=True)
    path = tmp_path / "settings.json"
    before = path.read_bytes()
    if valid:
        assert update_settings(tmp_path, assistant=raw)["assistant"] == raw
        assert load_settings(tmp_path)["assistant"] == raw
    else:
        with pytest.raises(ValueError):
            update_settings(tmp_path, assistant=raw)
        assert path.read_bytes() == before

    edited = tmp_path / "edited"
    edited.mkdir()
    (edited / "settings.json").write_text(json.dumps({"assistant": raw}), encoding="utf-8")
    assert load_settings(edited)["assistant"] == (raw if valid else None)


@pytest.mark.parametrize("legacy", [True, False, "yes"])
def test_a_legacy_hide_consent_reminder_key_loads_is_kept_on_update_and_can_no_longer_be_set(
        tmp_path, legacy):
    from core.settings import load_settings, update_settings
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"hide_consent_reminder": legacy, "live_transcript": False, "x": 1}),
                    encoding="utf-8")

    loaded = load_settings(tmp_path)
    assert loaded == {**DEFAULTS, "live_transcript": False}
    assert "hide_consent_reminder" not in loaded

    for value in (True, False):
        before = path.read_bytes()
        with pytest.raises(ValueError):
            update_settings(tmp_path, hide_consent_reminder=value)
        assert path.read_bytes() == before

    returned = update_settings(tmp_path, live_transcript=True)
    assert "hide_consent_reminder" not in returned
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk["hide_consent_reminder"] == legacy
    assert on_disk["x"] == 1
    assert on_disk["live_transcript"] is True

    missing = tmp_path / "missing"
    with pytest.raises(ValueError):
        update_settings(missing, hide_consent_reminder=True)
    assert not missing.exists()


def test_update_skipped_defaults_to_none_round_trips_a_plain_version_and_refuses_anything_else(tmp_path):
    from core.settings import load_settings, update_settings
    assert load_settings(tmp_path)["update_skipped"] is None

    assert update_settings(tmp_path, update_skipped="0.2.0")["update_skipped"] == "0.2.0"
    assert load_settings(tmp_path)["update_skipped"] == "0.2.0"
    assert update_settings(tmp_path, update_skipped=None)["update_skipped"] is None

    for bad in ("v0.2.0", "0.2", "", 5, True, "01.2.3", "0.2.0-rc1", "0.2.0\n", " 0.2.0", "1.2.3.4"):
        with pytest.raises(ValueError):
            update_settings(tmp_path, update_skipped=bad)
    assert load_settings(tmp_path)["update_skipped"] is None


def test_a_hand_edited_update_skipped_loads_as_none_and_leaves_the_other_keys_intact(tmp_path):
    from core.settings import load_settings
    for number, bad in enumerate(("latest", "v0.2.0", 7, True, ["0.2.0"], "")):
        folder = tmp_path / f"case{number}"
        folder.mkdir()
        (folder / "settings.json").write_text(
            json.dumps({"update_skipped": bad, "live_transcript": False, "mic_device": "Headset Mic"}),
            encoding="utf-8")
        assert load_settings(folder) == {**DEFAULTS, "live_transcript": False, "mic_device": "Headset Mic"}, bad


@pytest.mark.parametrize("raw, expected", [
    pytest.param(None, False, id="no-file"),
    pytest.param('{"done_chime": true}', True, id="true"),
    pytest.param('{"done_chime": "yes"}', False, id="string"),
    pytest.param('{"done_chime": 1}', False, id="number"),
    pytest.param('{"done_chime": null}', None, id="null"),
])
def test_done_chime_loads_off_unless_stored_as_a_bool_and_a_stored_null_stays_null(
        tmp_path, raw, expected):
    from core.settings import load_settings
    if raw is not None:
        (tmp_path / "settings.json").write_text(raw, encoding="utf-8")
    assert load_settings(tmp_path)["done_chime"] is expected


def test_done_chime_round_trips_beside_other_keys_and_rejects_a_non_bool_without_touching_the_file(
        tmp_path):
    from core.settings import load_settings, update_settings
    path = tmp_path / "settings.json"
    path.write_text('{"zz": 1, "mic_device": "Headset Mic"}', encoding="utf-8")

    assert update_settings(tmp_path, done_chime=True)["done_chime"] is True
    assert load_settings(tmp_path)["done_chime"] is True
    assert update_settings(tmp_path, done_chime=False)["done_chime"] is False
    assert load_settings(tmp_path)["done_chime"] is False
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk["zz"] == 1
    assert on_disk["mic_device"] == "Headset Mic"

    before = path.read_bytes()
    with pytest.raises(ValueError):
        update_settings(tmp_path, done_chime="yes")
    assert path.read_bytes() == before


@pytest.mark.parametrize("stored, expected", [
    pytest.param(None, False, id="no-file"),
    pytest.param('{"auto_process": true}', True, id="true"),
    pytest.param('{"auto_process": "yes"}', False, id="string"),
    pytest.param('{"auto_process": 1}', False, id="number"),
    pytest.param('{"auto_process": null}', None, id="null"),
])
def test_process_on_stop_is_on_only_for_a_stored_true(tmp_path, stored, expected):
    from core.settings import load_settings
    if stored is not None:
        (tmp_path / "settings.json").write_text(stored, encoding="utf-8")
    assert load_settings(tmp_path)["auto_process"] is expected


def test_process_on_stop_round_trips_beside_other_settings_and_refuses_a_non_bool(tmp_path):
    from core.settings import load_settings, update_settings
    path = tmp_path / "settings.json"
    path.write_text('{"done_chime": true, "future_key": 7}', encoding="utf-8")
    for on in (True, False):
        assert update_settings(tmp_path, auto_process=on)["auto_process"] is on
        assert load_settings(tmp_path)["auto_process"] is on
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert (on_disk["done_chime"], on_disk["future_key"]) == (True, 7)
    before = path.read_bytes()

    with pytest.raises(ValueError):
        update_settings(tmp_path, auto_process="yes")

    assert path.read_bytes() == before
