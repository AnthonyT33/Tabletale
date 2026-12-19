from types import SimpleNamespace

import pytest
from processing_fakes import Rig, make_cfg

LEGACY = ("A Dungeons & Dragons game on Roll20. Dungeon Master, initiative, saving throw, d20, "
          "hit points, armor class.")


def default():
    from core.campaign import DEFAULT_GLOSSARY
    return DEFAULT_GLOSSARY


def pair(initial_prompt, hotwords):
    return {"initial_prompt": initial_prompt, "hotwords": hotwords}


@pytest.mark.parametrize("prompt", [
    pytest.param(None, id="a-none"),
    pytest.param("", id="b-empty"),
    pytest.param(" \n\t ", id="c-whitespace-only"),
])
def test_an_empty_prompt_sends_nothing_to_whisper(prompt):
    from core.campaign import whisper_prompts
    assert whisper_prompts(prompt) == pair(None, None)


@pytest.mark.parametrize("prompt_of, expected_hotwords", [
    pytest.param(lambda d: d, None, id="a-the-default-alone"),
    pytest.param(lambda d: d + " Strahd, Ireena", "Strahd, Ireena", id="b-names-after-the-default"),
    pytest.param(lambda d: "  " + d + "\n Strahd,\n\n Ireena  ", "Strahd, Ireena",
                 id="c-whitespace-is-folded-before-matching-and-slicing"),
])
def test_the_current_default_stays_the_prompt_and_the_names_after_it_become_hotwords(
        prompt_of, expected_hotwords):
    from core.campaign import whisper_prompts
    assert whisper_prompts(prompt_of(default())) == pair(default(), expected_hotwords)


@pytest.mark.parametrize("prompt, expected_hotwords", [
    pytest.param(LEGACY, None, id="a-the-legacy-sentence-alone"),
    pytest.param(LEGACY + " Strahd", "Strahd", id="b-names-after-the-legacy-sentence"),
])
def test_the_legacy_default_is_recognised_and_sent_as_stored_not_rewritten(prompt, expected_hotwords):
    from core.campaign import whisper_prompts
    assert whisper_prompts(prompt) == pair(LEGACY, expected_hotwords)


@pytest.mark.parametrize("prompt_of, expected_of", [
    pytest.param(lambda d: "Strahd, Zoë", lambda d: "Strahd, Zoë", id="a-plain-names"),
    pytest.param(lambda d: d + "Strahd", lambda d: d + "Strahd", id="b-default-with-no-space-after-it"),
    pytest.param(lambda d: "Strahd. " + d, lambda d: "Strahd. " + d, id="c-default-not-first"),
    pytest.param(lambda d: "  Names:\n Zoë ", lambda d: "Names: Zoë", id="d-folded-whitespace"),
    pytest.param(lambda d: "Strahd. " + d + " Zoë", lambda d: "Strahd. " + d + " Zoë",
                 id="e-default-in-the-middle-is-not-cut-out"),
])
def test_a_prompt_that_does_not_start_with_a_known_default_goes_whole_to_hotwords(prompt_of, expected_of):
    from core.campaign import whisper_prompts
    assert whisper_prompts(prompt_of(default())) == pair(None, expected_of(default()))


@pytest.mark.parametrize("prompt, expected", [
    pytest.param([50, 60], pair([50, 60], None), id="a-token-ids-pass-through"),
    pytest.param([], pair(None, None), id="b-empty-list-is-no-prompt"),
])
def test_a_non_text_prompt_passes_through_as_the_initial_prompt_without_raising(prompt, expected):
    from core.campaign import whisper_prompts
    assert whisper_prompts(prompt) == expected


@pytest.mark.parametrize("typed, expected_hotwords", [
    pytest.param("", None, id="a-no-names"),
    pytest.param("  Zhaan,\nWaterdeep ", "Zhaan, Waterdeep", id="b-folded-names"),
    pytest.param("x" * 400, "x" * 400, id="c-a-full-length-list-is-not-cut"),
])
def test_what_the_campaign_writer_stores_splits_into_the_default_and_only_the_names(
        typed, expected_hotwords):
    from core.campaign import glossary_prompt, whisper_prompts
    result = whisper_prompts(glossary_prompt(typed))
    assert result == pair(default(), expected_hotwords)
    assert result["hotwords"] is None or default() not in result["hotwords"]


def final_kwargs(word_timestamps, initial_prompt, hotwords):
    return {"language": "en", "beam_size": 5, "vad_filter": True, "condition_on_previous_text": False,
            "word_timestamps": word_timestamps, "initial_prompt": initial_prompt, "hotwords": hotwords}


@pytest.mark.parametrize("final, expected_ip, expected_hw", [
    pytest.param({"initial_prompt": lambda d: d + " Strahd, Zoë"}, lambda d: d, "Strahd, Zoë",
                 id="a-default-plus-names"),
    pytest.param({"initial_prompt": lambda d: d, "hotwords": "Evil"}, lambda d: d, None,
                 id="c-a-stray-hotwords-key-in-the-config-is-ignored"),
])
def test_the_final_pass_sends_the_split_prompt_on_both_tracks_and_nothing_else_changes(
        tmp_path, final, expected_ip, expected_hw):
    d = default()
    cfg = make_cfg(**{k: (v(d) if callable(v) else v) for k, v in final.items()})
    rig = Rig(tmp_path, cfg=cfg)
    rig.run()
    assert rig.engines.transcribe_kwargs == {
        "mic": final_kwargs(False, expected_ip(d), expected_hw),
        "game": final_kwargs(True, expected_ip(d), expected_hw)}


class RecordingModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, path, **kw):
        self.calls.append((path, kw))
        return iter(()), SimpleNamespace(duration=1.0)


def run_live(tmp_path, monkeypatch, final):
    import live
    model = RecordingModel()
    monkeypatch.setattr(live, "load_whisper", lambda *a, **k: model)
    cfg = {"live": {"model": "m", "device": "cpu", "compute_type": "int8", "language": "en"},
           "session": {"my_name": "Quinn", "table_label": "Table"}, "final": final}
    transcriber = live.LiveTranscriber(cfg, tmp_path)
    paths = {"mic": tmp_path / "mic.flac", "table": tmp_path / "table.flac"}
    transcriber.submit(0.0, paths)
    transcriber.q.put(None)
    transcriber.run()
    return {path: kw for path, kw in model.calls}, paths


@pytest.mark.parametrize("final_of, expected_ip_of, expected_hw", [
    pytest.param(lambda d: {"initial_prompt": d + " Strahd"}, lambda d: d, "Strahd", id="a-default-plus-names"),
    pytest.param(lambda d: {}, lambda d: None, None, id="b-no-prompt"),
    pytest.param(lambda d: {"initial_prompt": "Strahd, Zoë"}, lambda d: None, "Strahd, Zoë",
                 id="c-names-only"),
    pytest.param(lambda d: {"initial_prompt": LEGACY}, lambda d: LEGACY, None,
                 id="d-the-legacy-default-from-an-old-config"),
])
def test_the_live_transcript_sends_the_split_prompt_for_the_mic_and_the_table_chunk(
        tmp_path, monkeypatch, final_of, expected_ip_of, expected_hw):
    d = default()
    calls, paths = run_live(tmp_path, monkeypatch, final_of(d))
    expected = {"language": "en", "beam_size": 1, "vad_filter": True, "condition_on_previous_text": False,
                "initial_prompt": expected_ip_of(d), "hotwords": expected_hw}
    assert calls == {str(paths["mic"]): expected, str(paths["table"]): expected}
