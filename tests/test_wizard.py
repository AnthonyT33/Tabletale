import json
from pathlib import Path

import pytest

import core.settings

EXPECTED_ORDER = ["welcome", "data_folder", "hardware", "install", "hf_account", "model_terms",
                  "create_token", "verify_download", "audio", "campaign"]


def settings_with(folder, **values):
    from core.settings import update_settings
    return update_settings(folder, **values)


def fail_writes(monkeypatch, on_call):
    """Make core.settings' atomic write raise OSError from its `on_call`-th call onwards."""
    real = core.settings.atomic_write_json
    calls = []

    def wrapper(path, data):
        calls.append(path)
        if len(calls) >= on_call:
            raise OSError("disk says no")
        return real(path, data)

    monkeypatch.setattr(core.settings, "atomic_write_json", wrapper)


def test_a_first_run_lists_every_step_in_the_documented_order(tmp_path):
    from core.settings import load_settings
    from core.wizard import STEPS, step_status, steps_to_run
    assert list(STEPS) == EXPECTED_ORDER
    status = step_status(load_settings(tmp_path), False)
    assert steps_to_run(status, "first_run") == EXPECTED_ORDER
    for token in (False, True):
        assert step_status({"wizard_done": ["install"]}, token)["install"] is True
        assert step_status({"wizard_done": []}, token)["install"] is False


def test_verify_download_is_done_only_with_a_stored_token_and_unknown_ids_are_not_steps(tmp_path):
    from core.settings import load_settings
    from core.wizard import STEPS, step_status
    (tmp_path / "settings.json").write_text(
        json.dumps({"wizard_done": ["welcome", "verify_download", "future"]}), encoding="utf-8")
    settings = load_settings(tmp_path)

    without_token = step_status(settings, False)
    assert set(without_token) == set(STEPS)
    assert without_token["welcome"] is True
    assert {s for s, done in without_token.items() if done} == {"welcome"}

    with_token = step_status(settings, True)
    assert with_token["verify_download"] is True
    assert with_token["welcome"] is True
    assert {s for s, done in with_token.items() if done} == {"welcome", "verify_download"}

    assert step_status({"wizard_done": []}, True)["verify_download"] is False


@pytest.mark.parametrize("done, mode, step, expected", [
    pytest.param(["welcome", "hardware"], "first_run", None,
                 lambda steps: [s for s in steps if s not in ("welcome", "hardware")],
                 id="first-run-skips-done-steps"),
    pytest.param("ALL", "first_run", None, lambda steps: [], id="first-run-all-done"),
    pytest.param("ALL", "all", None, lambda steps: steps, id="all-reruns-everything"),
    pytest.param(["welcome"], "all", None, lambda steps: steps, id="all-with-some-done"),
    pytest.param("ALL", "one", "verify_download", lambda steps: ["verify_download"],
                 id="one-reruns-a-done-step"),
    pytest.param([], "one", "audio", lambda steps: ["audio"], id="one-runs-an-undone-step"),
    pytest.param([], "one", "bogus", ValueError, id="one-unknown-step"),
    pytest.param([], "x", None, ValueError, id="unknown-mode"),
])
def test_run_modes_pick_the_steps_to_show(done, mode, step, expected):
    from core.wizard import STEPS, step_status, steps_to_run
    done = list(STEPS) if done == "ALL" else done
    status = step_status({"wizard_done": done}, True)
    if expected is ValueError:
        with pytest.raises(ValueError):
            steps_to_run(status, mode, step)
        return
    assert steps_to_run(status, mode, step) == expected(list(STEPS))


def test_marking_a_step_done_adds_it_once_keeps_everything_else_and_rejects_unknown_steps(tmp_path):
    from core.settings import load_settings
    from core.wizard import mark_done
    folder = tmp_path / "cfg"
    folder.mkdir()
    path = folder / "settings.json"
    path.write_text(json.dumps({"hide_consent_reminder": True, "wizard_done": ["future"], "x": 1}),
                    encoding="utf-8")

    assert mark_done(folder, "verify_download") == "ok"
    assert load_settings(folder)["wizard_done"] == ["future", "verify_download"]
    assert mark_done(folder, "verify_download") == "ok"
    assert load_settings(folder)["wizard_done"] == ["future", "verify_download"]
    assert mark_done(folder, "install") == "ok"
    assert load_settings(folder)["wizard_done"] == ["future", "verify_download", "install"]
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk["hide_consent_reminder"] is True
    assert on_disk["x"] == 1

    before = path.read_bytes()
    with pytest.raises(ValueError):
        mark_done(folder, "bogus")
    assert path.read_bytes() == before

    not_a_folder = tmp_path / "afile"
    not_a_folder.write_text("x", encoding="utf-8")
    assert mark_done(not_a_folder, "welcome") == "failed"


@pytest.mark.parametrize("env, path, expected", [
    ({"OneDrive": r"C:\Users\a\OneDrive"}, r"C:\Users\a\OneDrive\Documents\DnD Transcriber", True),
    ({"OneDrive": r"C:\Users\a\OneDrive"}, r"c:\users\A\onedrive\documents", True),
    ({"OneDrive": r"C:\Users\a\OneDrive"}, r"C:\Users\a\OneDriveX\Docs", False),
    ({"OneDrive": r"C:\Users\a\OneDrive"}, r"C:\Users\a\Documents\DnD Transcriber", False),
    ({"OneDrive": r"F:\Sync"}, r"F:\Sync\Documents", True),
    ({"ONEDRIVE": r"F:\Sync"}, r"F:\Sync\x", True),
    ({"OneDriveConsumer": r"E:\Cloud"}, r"E:\Cloud\x", True),
    ({"OneDriveCommercial": r"D:\Work\Contoso Files"}, r"D:\Work\Contoso Files\x", True),
    ({"OneDrive": ""}, r"C:\x", False),
    ({"OneDrive": "C:\\"}, r"C:\x", False),
    ({}, r"C:\Users\a\OneDrive - Contoso\Documents", True),
    ({}, r"C:\Users\a\OneDrive\Documents", True),
    ({}, r"C:\Users\a\Documents", False),
])
def test_in_onedrive_matches_whole_path_components_under_a_onedrive_root(env, path, expected):
    from core.wizard import in_onedrive
    assert in_onedrive(path, env) is expected


@pytest.fixture
def cloud(tmp_path):
    root = tmp_path / "OneDrive"
    return root / "DnD", {"OneDrive": str(root)}


def test_saving_a_data_folder_creates_it_and_records_the_choice_and_progress_in_one_write(
        tmp_path, cloud, monkeypatch):
    from core.settings import load_settings
    from core.wizard import save_data_root
    cfg = tmp_path / "cfg"
    settings_with(cfg, wizard_done=["welcome"])

    target = tmp_path / "Data"
    assert save_data_root(cfg, target, {}) == "ok"
    assert target.is_dir()
    saved = load_settings(cfg)
    assert saved["data_root"] == str(target)
    assert saved["wizard_done"] == ["welcome", "data_folder"]

    cloud_path, cloud_env = cloud
    assert save_data_root(cfg, cloud_path, cloud_env, allow_cloud=True) == "ok"
    assert cloud_path.is_dir()
    assert load_settings(cfg)["data_root"] == str(cloud_path)

    fail_writes(monkeypatch, on_call=2)
    second = tmp_path / "Second"
    assert save_data_root(cfg, second, {}) == "ok"
    final = load_settings(cfg)
    assert final["data_root"] == str(second)
    assert final["wizard_done"] == ["welcome", "data_folder"]


def test_a_refused_or_failed_data_folder_creates_nothing_and_leaves_settings_alone(
        tmp_path, cloud, monkeypatch):
    from core.wizard import save_data_root
    cloud_path, cloud_env = cloud
    fresh = tmp_path / "fresh-cfg"
    assert save_data_root(fresh, cloud_path, cloud_env) == "onedrive"
    assert not cloud_path.exists()
    assert not (fresh / "settings.json").exists()

    cfg = tmp_path / "cfg"
    settings_with(cfg, wizard_done=["welcome"])
    path = cfg / "settings.json"
    before = path.read_bytes()

    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError):
        save_data_root(cfg, "rel", {})
    assert not (tmp_path / "rel").exists()

    blocker = tmp_path / "plain-file"
    blocker.write_text("x", encoding="utf-8")
    assert save_data_root(cfg, blocker / "sub", {}) == "failed"
    assert path.read_bytes() == before

    fail_writes(monkeypatch, on_call=1)
    assert save_data_root(cfg, tmp_path / "Data", {}) == "failed"
    assert path.read_bytes() == before


def test_the_effective_data_folder_is_the_saved_one_or_the_default(tmp_path):
    from core.settings import load_settings
    from core.wizard import effective_data_root
    default = tmp_path / "default"
    assert effective_data_root(load_settings(tmp_path), default) == default
    chosen = tmp_path / "chosen"
    saved = settings_with(tmp_path, data_root=str(chosen))
    result = effective_data_root(saved, default)
    assert isinstance(result, Path)
    assert result == chosen


@pytest.mark.parametrize("live, final, wrapper_from, expected", [
    pytest.param(None, None, None, "ok", id="keep-recommendation"),
    pytest.param("fastest", "most_accurate", None, "ok", id="explicit-tiers"),
    pytest.param("turbo", None, None, ValueError, id="invalid-live"),
    pytest.param("balanced", "turbo", None, ValueError, id="invalid-final"),
    pytest.param("fastest", "most_accurate", 2, "ok", id="second-write-would-fail"),
    pytest.param("fastest", "most_accurate", 1, "failed", id="write-fails"),
])
def test_saving_the_model_choice_writes_both_tiers_and_progress_together_or_not_at_all(
        tmp_path, monkeypatch, live, final, wrapper_from, expected):
    from core.settings import load_settings
    from core.wizard import save_model_choice
    settings_with(tmp_path, wizard_done=["welcome"], live_tier="balanced", final_tier="balanced")
    path = tmp_path / "settings.json"
    before = path.read_bytes()
    if wrapper_from:
        fail_writes(monkeypatch, on_call=wrapper_from)

    if expected is ValueError:
        with pytest.raises(ValueError):
            save_model_choice(tmp_path, live, final)
    else:
        assert save_model_choice(tmp_path, live, final) == expected

    saved = load_settings(tmp_path)
    if expected == "ok":
        assert (saved["live_tier"], saved["final_tier"]) == (live, final)
        assert saved["wizard_done"] == ["welcome", "hardware"]
    else:
        assert path.read_bytes() == before
        assert "hardware" not in saved["wizard_done"]


NEW_MESSAGES = {
    "hw_gpu_fast": ["gpu"], "hw_gpu_small": ["gpu"], "hw_gpu_unusable": ["gpu"], "hw_cpu": [],
    "hw_summary": ["cores", "ram_gb"], "token_ok": ["masked"], "token_unknown": [],
    "token_terms": ["models"], "token_fine_grained": [], "token_no_internet": [],
    "token_unexpected": [], "token_store_failed": [], "token_remove_failed": [],
    "data_folder_onedrive": ["path"], "data_folder_failed": ["path"],
    "setup_save_failed": ["path"],
}
FILL = {"gpu": "GPU-NAME", "cores": 6, "ram_gb": 16, "masked": "hf_…1234",
        "models": "pyannote/one and pyannote/two", "path": r"C:\Some\Folder"}


@pytest.mark.parametrize("key, placeholders", sorted(NEW_MESSAGES.items()))
def test_each_wizard_message_exists_fills_exactly_its_placeholders_and_names_no_assistant(
        key, placeholders):
    from app.messages import MESSAGES
    text = MESSAGES[key].format(**{name: FILL[name] for name in placeholders})
    assert "{" not in text and "}" not in text
    for name in placeholders:
        assert str(FILL[name]) in text
    lowered = text.lower()
    for assistant in ("claude", "chatgpt", "gemini", "copilot"):
        assert assistant not in lowered
    assert "hf_SENTINEL" not in text


def test_the_terms_message_names_both_gated_models_it_is_given():
    from app.messages import MESSAGES
    from core.hf_token import REPOS
    text = MESSAGES["token_terms"].format(models=" and ".join(REPOS))
    assert REPOS[0] in text and REPOS[1] in text


@pytest.mark.parametrize("mic, speaker, wrapper_from, expected", [
    pytest.param("Headset Mic", "Headphones (USB)", None, "ok", id="named-devices"),
    pytest.param("", "", None, "ok", id="windows-defaults"),
    pytest.param("Headset Mic", "Headphones (USB)", 2, "ok", id="second-write-would-fail"),
    pytest.param(5, "Headphones (USB)", None, ValueError, id="non-string-mic"),
    pytest.param("Headset Mic", None, None, ValueError, id="non-string-speaker"),
    pytest.param("Headset Mic", "Headphones (USB)", 1, "failed", id="write-fails"),
])
def test_saving_the_audio_devices_writes_both_names_and_progress_together_or_not_at_all(
        tmp_path, monkeypatch, mic, speaker, wrapper_from, expected):
    from core.settings import load_settings
    from core.wizard import save_audio_devices
    settings_with(tmp_path, wizard_done=["welcome", "hardware"], mic_device="Old USB Mic",
                  speaker_device="Old Speakers")
    path = tmp_path / "settings.json"
    before = path.read_bytes()
    writes = []
    real = core.settings.atomic_write_json
    monkeypatch.setattr(core.settings, "atomic_write_json",
                        lambda target, data: (writes.append(target), real(target, data))[1])
    if wrapper_from:
        fail_writes(monkeypatch, on_call=wrapper_from)

    if expected is ValueError:
        with pytest.raises(ValueError):
            save_audio_devices(tmp_path, mic, speaker)
        assert path.read_bytes() == before
        return
    assert save_audio_devices(tmp_path, mic, speaker) == expected

    saved = load_settings(tmp_path)
    if expected == "ok":
        assert (saved["mic_device"], saved["speaker_device"]) == (mic, speaker)
        assert saved["wizard_done"] == ["welcome", "hardware", "audio"]
        assert len(writes) == 1
        if wrapper_from is None:
            assert save_audio_devices(tmp_path, mic, speaker) == "ok"
            assert load_settings(tmp_path)["wizard_done"] == ["welcome", "hardware", "audio"]
    else:
        assert path.read_bytes() == before
        assert "audio" not in saved["wizard_done"]
