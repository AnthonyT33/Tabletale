import copy
import tomllib
from pathlib import Path

import pytest
from processing_fakes import Rig, make_cfg, msg_campaign, snapshot

DM = ("", "Dungeon Master")


@pytest.mark.parametrize("rows, expected", [
    pytest.param([(" Quinn ", "Dungeon Master"), ("", ""), ("Dave", " Thorin Ironfoot "),
                  ("Zoë", "")],
                 [("Quinn", "Dungeon Master"), ("Dave", "Thorin Ironfoot"), ("Zoë", "")],
                 id="a-fields-are-stripped-blank-rows-skipped-and-row-order-kept"),
    pytest.param([], [], id="b-no-rows-give-no-players"),
    pytest.param([("  ", " \t")], [], id="c-a-row-of-only-whitespace-counts-as-blank-and-is-skipped"),
])
def test_clean_party_strips_each_field_skips_fully_blank_rows_and_keeps_row_order(rows, expected):
    from core.campaign import clean_party
    party = clean_party(iter(rows))
    assert isinstance(party, dict)
    assert list(party.items()) == expected


@pytest.mark.parametrize("rows, kind, name", [
    pytest.param([("", "Thorin")], "players_blank_name", None, id="a-empty-name-with-a-character"),
    pytest.param([("  ", "Thorin")], "players_blank_name", None, id="b-whitespace-name"),
    pytest.param([DM], "players_blank_name", None, id="c-the-untouched-starting-row"),
    pytest.param([("Dave", "Thorin"), ("Quinn", "DM"), (" dave ", "Aurora")],
                 "players_duplicate", "Dave", id="d-duplicate-by-case-names-the-earlier-spelling"),
    pytest.param([("Straße", "x"), ("STRASSE", "y")], "players_duplicate", "Straße",
                 id="e-duplicate-by-casefold-not-lower"),
])
def test_clean_party_refuses_a_character_without_a_name_and_a_repeated_name(rows, kind, name):
    from core.campaign import PartyError, clean_party
    with pytest.raises(PartyError) as caught:
        clean_party(rows)
    assert caught.value.kind == kind
    assert caught.value.name == name
    assert isinstance(caught.value, ValueError)


@pytest.mark.parametrize("rows", [
    pytest.param([(5, "x")], id="a-name-is-not-text"),
    pytest.param([("Dave", None)], id="b-character-is-not-text"),
])
def test_clean_party_raises_a_plain_value_error_for_a_field_that_is_not_text(rows):
    from core.campaign import PartyError, clean_party
    with pytest.raises(ValueError) as caught:
        clean_party(rows)
    assert not isinstance(caught.value, PartyError)


def test_party_toml_renders_basic_string_lines_escapes_what_toml_needs_and_keeps_other_text_readable():
    from core.campaign import party_toml
    assert party_toml({"Quinn": "Dungeon Master", "Zoë": "Ra"}) == (
        '[party]\n"Quinn" = "Dungeon Master"\n"Zoë" = "Ra"\n')
    assert party_toml({}) == "[party]\n"

    party = {'Dave "D"': 'C:\\new\\Aurora', "A\x01B": "x\x7fy\tz"}
    text = party_toml(party)
    assert tomllib.loads(text)["party"] == party
    assert text == ('[party]\n"Dave \\"D\\"" = "C:\\\\new\\\\Aurora"\n'
                    '"A\\u0001B" = "x\\u007Fy\\u0009z"\n')
    assert "\x01" not in text and "\x7f" not in text and "\t" not in text


def test_save_campaign_replaces_the_file_whole_leaves_no_temp_file_and_never_makes_the_folder(tmp_path):
    import core.campaign
    from core.campaign import CAMPAIGN_FILE, DEFAULT_GLOSSARY, campaign_toml, save_campaign
    from core.handoff import build_handoff
    assert CAMPAIGN_FILE == "campaign.toml"
    folder = tmp_path / "Curse of Strahd"
    folder.mkdir()
    target = folder / "campaign.toml"
    target.write_text("old", encoding="utf-8")
    party = {"Quinn": "Dungeon Master", "Dave": "Thorin Ironfoot"}

    save_campaign(folder, party, 3, DEFAULT_GLOSSARY)

    assert target.read_text(encoding="utf-8") == campaign_toml(party, 3, DEFAULT_GLOSSARY)
    assert [p.name for p in folder.iterdir()] == ["campaign.toml"]
    loaded = tomllib.loads(target.read_text(encoding="utf-8"))["party"]
    handoff = build_handoff("P", loaded, None, None, "T")
    assert "# 1. Who plays whom\n\n- Quinn: Dungeon Master\n- Dave: Thorin Ironfoot\n" in handoff

    missing = tmp_path / "Not made"
    with pytest.raises(OSError):
        save_campaign(missing, party, 3, DEFAULT_GLOSSARY)
    assert not missing.exists()
    assert not hasattr(core.campaign, "save_party")


@pytest.mark.parametrize("text, expected", [
    pytest.param("4", 4, id="plain"),
    pytest.param(" 4 ", 4, id="surrounding-spaces-are-stripped"),
    pytest.param("04", 4, id="leading-zero"),
    pytest.param("1", 1, id="the-smallest-valid-count"),
    pytest.param("12", 12, id="two-digits"),
])
def test_clean_on_call_accepts_a_stripped_run_of_ascii_digits_of_at_least_one(text, expected):
    from core.campaign import clean_on_call
    result = clean_on_call(text)
    assert result == expected
    assert type(result) is int


@pytest.mark.parametrize("text", [
    pytest.param("", id="empty"),
    pytest.param("  ", id="whitespace"),
    pytest.param("0", id="zero"),
    pytest.param("00", id="two-zeros"),
    pytest.param("-1", id="negative"),
    pytest.param("+3", id="plus-sign"),
    pytest.param("2.5", id="decimal"),
    pytest.param("three", id="word"),
    pytest.param("3_0", id="underscore"),
    pytest.param("\uff13", id="full-width-digit"),
    pytest.param("1e1", id="exponent"),
])
def test_clean_on_call_refuses_anything_but_a_whole_ascii_number_of_at_least_one(text):
    from core.campaign import PartyError, clean_on_call
    with pytest.raises(PartyError) as caught:
        clean_on_call(text)
    assert caught.value.kind == "on_call_invalid"
    assert caught.value.name is None


@pytest.mark.parametrize("value", [pytest.param(4, id="int"), pytest.param(None, id="none")])
def test_clean_on_call_raises_a_plain_value_error_for_something_that_is_not_text(value):
    from core.campaign import PartyError, clean_on_call
    with pytest.raises(ValueError) as caught:
        clean_on_call(value)
    assert not isinstance(caught.value, PartyError)


def test_clean_glossary_folds_every_run_of_whitespace_to_one_space_and_the_default_matches_config():
    from core.campaign import DEFAULT_GLOSSARY, clean_glossary
    assert clean_glossary("  Strahd von Zarovich,\tIreena\nBarovia  ") == (
        "Strahd von Zarovich, Ireena Barovia")
    assert clean_glossary("") == ""
    assert clean_glossary(" \t\n") == ""
    assert clean_glossary("Zo\u00eb  \u00c6rindel") == "Zo\u00eb \u00c6rindel"
    with pytest.raises(ValueError):
        clean_glossary(5)
    config = tomllib.loads((Path(__file__).resolve().parent.parent / "config.toml")
                           .read_text(encoding="utf-8"))
    assert DEFAULT_GLOSSARY == config["final"]["initial_prompt"]


@pytest.mark.parametrize("text, expected", [
    pytest.param("", "", id="a-blank-gives-the-default-alone"),
    pytest.param(" \t\n ", "", id="b-whitespace-only-gives-the-default-alone"),
    pytest.param("  Zhaan,\nWaterdeep\n\n Strahd  ", " Zhaan, Waterdeep Strahd",
                 id="c-terms-follow-the-default-after-one-space-and-are-folded"),
    pytest.param(5, ValueError, id="d-not-text-is-a-plain-value-error"),
])
def test_glossary_prompt_puts_the_default_first_then_the_folded_terms(text, expected):
    from core.campaign import DEFAULT_GLOSSARY, PartyError, glossary_prompt
    if expected is ValueError:
        with pytest.raises(ValueError) as caught:
            glossary_prompt(text)
        assert not isinstance(caught.value, PartyError)
    else:
        assert glossary_prompt(text) == DEFAULT_GLOSSARY + expected


@pytest.mark.parametrize("text, terms", [
    pytest.param("x" * 400, "x" * 400, id="a-400-characters-is-accepted"),
    pytest.param("x" * 401, None, id="b-401-characters-is-refused"),
    pytest.param("x" * 200 + " \n\t " + "y" * 199, "x" * 200 + " " + "y" * 199,
                 id="c-length-is-counted-after-folding-not-on-the-raw-text"),
    pytest.param("\u00eb" * 400, "\u00eb" * 400, id="d-length-is-counted-in-characters-not-bytes"),
])
def test_glossary_prompt_limits_the_folded_terms_to_400_characters_and_never_cuts(text, terms):
    from core.campaign import DEFAULT_GLOSSARY, PartyError, glossary_prompt
    if terms is None:
        with pytest.raises(PartyError) as caught:
            glossary_prompt(text)
        assert caught.value.kind == "glossary_too_long"
        assert isinstance(caught.value, ValueError)
    else:
        assert glossary_prompt(text) == DEFAULT_GLOSSARY + " " + terms


def test_campaign_toml_writes_the_party_then_a_final_table_with_an_integer_count_and_a_quoted_prompt():
    from core.campaign import campaign_toml
    assert campaign_toml({"Quinn": "Dungeon Master"}, 4, "Strahd, Zo\u00eb") == (
        '[party]\n"Quinn" = "Dungeon Master"\n\n[final]\nnum_table_speakers = 4\n'
        'initial_prompt = "Strahd, Zo\u00eb"\n')
    assert campaign_toml({}, 1, "") == (
        '[party]\n\n[final]\nnum_table_speakers = 1\ninitial_prompt = ""\n')

    glossary = 'Say "hi" C:\\x\x01'
    text = campaign_toml({"Quinn": "DM"}, 2, glossary)
    assert tomllib.loads(text)["final"]["initial_prompt"] == glossary
    assert '\\"' in text and "\\\\" in text and "\\u0001" in text

    for bad_count in (True, 0, "4"):
        with pytest.raises(ValueError):
            campaign_toml({}, bad_count, "x")
    with pytest.raises(ValueError):
        campaign_toml({}, 2, None)


@pytest.mark.parametrize("glossary, prompt, hotwords", [
    pytest.param("Strahd, Ireena", None, "Strahd, Ireena", id="a-a-glossary-reaches-whisper-on-both-tracks"),
    pytest.param("", None, None, id="b-an-empty-glossary-means-no-prompt"),
])
def test_a_saved_campaign_final_table_drives_the_processor_speaker_count_and_prompt(
        tmp_path, glossary, prompt, hotwords):
    from core.campaign import save_campaign
    folder = tmp_path / "camp"
    folder.mkdir()
    save_campaign(folder, {"Quinn": "DM"}, 4, glossary)
    final = tomllib.loads((folder / "campaign.toml").read_text(encoding="utf-8"))["final"]

    rig = Rig(tmp_path / "rig", cfg=make_cfg(**final))
    rig.run()

    assert (rig.engines.diarize_calls[0]["min_speakers"], rig.engines.diarize_calls[0]["max_speakers"]) == (4, 5)
    for track in ("mic", "game"):
        kwargs = rig.engines.transcribe_kwargs[track]
        assert (kwargs["initial_prompt"], kwargs["hotwords"]) == (prompt, hotwords)


OLD_DEFAULT_SENTENCE = ("A Dungeons & Dragons game on Roll20. Dungeon Master, initiative, saving throw, d20, "
                        "hit points, armor class.")


@pytest.mark.parametrize("prompt_of, expected_of", [
    pytest.param(lambda default: default + " Strahd, Ireena", lambda default: (default, "Strahd, Ireena"),
                 id="a-the-current-default-is-not-added-again"),
    pytest.param(lambda default: OLD_DEFAULT_SENTENCE + " Strahd",
                 lambda default: (OLD_DEFAULT_SENTENCE, "Strahd"),
                 id="b-the-old-default-sentence-is-not-rewritten"),
])
def test_a_stored_prompt_reaches_whisper_on_both_tracks_as_the_opening_sentence_plus_hotword_names(
        tmp_path, prompt_of, expected_of):
    from core.campaign import DEFAULT_GLOSSARY, overlay_campaign_final, save_campaign
    prompt = prompt_of(DEFAULT_GLOSSARY)
    folder = tmp_path / "camp"
    folder.mkdir()
    save_campaign(folder, {"Quinn": "DM"}, 4, prompt)

    rig = Rig(tmp_path / "rig", cfg=overlay_campaign_final(make_cfg(), folder))
    rig.run()

    for track in ("mic", "game"):
        kwargs = rig.engines.transcribe_kwargs[track]
        assert (kwargs["initial_prompt"], kwargs["hotwords"]) == expected_of(DEFAULT_GLOSSARY)


def put(text):
    return lambda folder: (folder / "campaign.toml").write_bytes(
        text if isinstance(text, bytes) else text.encode("utf-8"))


def put_saved_campaign(folder):
    from core.campaign import save_campaign
    save_campaign(folder, {"Quinn": "DM"}, 4, "Strahd, Ireena")


def make_directory(folder):
    (folder / "campaign.toml").mkdir()


FINAL_PICKY_FILE = """\
hf_token = "x"

[party]
"Zed" = "Z"

[final]
num_table_speakers = 0
initial_prompt = ""
hf_token = "hf_campaign"
model = "m-campaign"
device = "cuda"
compute_type = "float16"
language = "de"
beam_size = 1
match_threshold = 0.9
"""


@pytest.mark.parametrize("write, overrides", [
    pytest.param(lambda folder: None, {}, id="a-no-file-is-a-no-op"),
    pytest.param(put('[party]\n"Zed" = "Z"\n'), {}, id="b-a-file-with-no-final-table-is-a-no-op"),
    pytest.param(put_saved_campaign, {"num_table_speakers": 4, "initial_prompt": "Strahd, Ireena"},
                 id="c-a-saved-campaign-overrides-both-keys"),
    pytest.param(put(FINAL_PICKY_FILE), {"num_table_speakers": 0, "initial_prompt": ""},
                 id="d-only-the-two-keys-are-taken-and-zero-and-empty-count"),
    pytest.param(put('[final]\ninitial_prompt = "Zoë"\n'), {"initial_prompt": "Zoë"},
                 id="e-a-missing-key-leaves-the-config-value"),
    pytest.param(put(b"\xef\xbb\xbf[final]\nnum_table_speakers = 2\n"), {"num_table_speakers": 2},
                 id="f-a-utf8-bom-is-accepted"),
])
def test_overlay_campaign_final_returns_a_new_config_with_only_the_two_final_keys_replaced(
        tmp_path, write, overrides):
    from core.campaign import overlay_campaign_final
    folder = tmp_path / "camp"
    folder.mkdir()
    write(folder)
    cfg = make_cfg()
    before = copy.deepcopy(cfg)
    files_before = snapshot(folder)
    listing_before = sorted(p.name for p in folder.iterdir())

    out = overlay_campaign_final(cfg, folder)

    assert out is not cfg
    assert out["final"] is not cfg["final"]
    assert cfg == before
    assert snapshot(folder) == files_before
    assert sorted(p.name for p in folder.iterdir()) == listing_before
    expected = copy.deepcopy(before)
    expected["final"].update(overrides)
    assert out == expected
    assert "hf_token" not in out
    for key, value in overrides.items():
        assert type(out["final"][key]) is type(value)


REFUSED_FILES = [
    pytest.param(put("[final"), id="toml-syntax-error"),
    pytest.param(put(b'[final]\ninitial_prompt = "\xff"\n'), id="not-utf8"),
    pytest.param(make_directory, id="campaign-toml-is-a-directory"),
    pytest.param(put("final = 3\n"), id="final-is-not-a-table"),
    pytest.param(put('[final]\nnum_table_speakers = "4"\n'), id="count-is-a-string"),
    pytest.param(put("[final]\nnum_table_speakers = true\n"), id="count-is-a-bool"),
    pytest.param(put("[final]\nnum_table_speakers = -1\n"), id="count-is-negative"),
    pytest.param(put("[final]\nnum_table_speakers = 2.5\n"), id="count-is-a-float"),
    pytest.param(put("[final]\ninitial_prompt = 5\n"), id="prompt-is-an-int"),
    pytest.param(put('[final]\ninitial_prompt = ["a"]\n'), id="prompt-is-a-list"),
]


@pytest.mark.parametrize("write", REFUSED_FILES)
def test_overlay_campaign_final_refuses_an_unusable_file_with_one_plain_message_and_changes_nothing(
        tmp_path, write):
    from core.campaign import CampaignFileError, overlay_campaign_final
    folder = tmp_path / "camp"
    folder.mkdir()
    write(folder)
    cfg = make_cfg()
    before = copy.deepcopy(cfg)
    with pytest.raises(CampaignFileError) as caught:
        overlay_campaign_final(cfg, folder)
    assert caught.value.kind == "campaign_file_unusable"
    assert isinstance(caught.value, ValueError)
    assert str(caught.value) == msg_campaign(str(folder / "campaign.toml"))
    assert cfg == before


PARTY = '[party]\n"Zed" = "Z"\n"Ann" = "Elf"\n[final]\nnum_table_speakers = 4\n'
PARTY_AND_SECRETS = ('hf_token = "hf_top"\n' + PARTY
                     + 'hf_token = "hf_campaign"\nmodel = "m-campaign"\ndevice = "cuda"\n')


def dm_cfg():
    cfg = make_cfg()
    cfg["session"]["my_name"] = "Anthony"
    cfg["session"]["note"] = "kept"
    return cfg


def bare_cfg():
    cfg = dm_cfg()
    del cfg["session"], cfg["party"]
    return cfg


def expected_with(before, party, my_name, **final):
    out = copy.deepcopy(before)
    out["party"] = party
    if my_name is not None:
        out["session"] = {**before.get("session", {}), "my_name": my_name}
    out["final"].update(final)
    return out


@pytest.mark.parametrize("text, make, expect", [
    pytest.param(None, dm_cfg, lambda b: b, id="a-no-file-gives-an-equal-copy"),
    pytest.param(PARTY, dm_cfg, lambda b: expected_with(
        b, {"Zed": "Z", "Ann": "Elf"}, "Zed", num_table_speakers=4),
        id="b-the-party-replaces-the-old-one-and-the-first-key-is-the-dm"),
    pytest.param("[party]\n", dm_cfg, lambda b: expected_with(b, {}, None),
                 id="c-an-empty-party-replaces-with-nothing-and-keeps-the-dm-name"),
    pytest.param("[final]\nnum_table_speakers = 4\n", dm_cfg, lambda b: expected_with(
        b, b["party"], None, num_table_speakers=4), id="d-no-party-table-leaves-party-and-dm-name"),
    pytest.param(PARTY_AND_SECRETS, dm_cfg, lambda b: expected_with(
        b, {"Zed": "Z", "Ann": "Elf"}, "Zed", num_table_speakers=4),
        id="e-token-model-and-device-are-never-taken"),
    pytest.param(PARTY, bare_cfg, lambda b: {**b, "party": {"Zed": "Z", "Ann": "Elf"},
                                             "session": {"my_name": "Zed"},
                                             "final": {**b["final"], "num_table_speakers": 4}},
                 id="f-a-config-without-session-or-party-gains-both"),
])
def test_overlay_campaign_lays_the_party_and_the_dm_name_over_a_copy_and_never_touches_the_input(
        tmp_path, text, make, expect):
    from core.campaign import overlay_campaign
    folder = tmp_path / "camp"
    folder.mkdir()
    if text is not None:
        put(text)(folder)
    cfg = make()
    before = copy.deepcopy(cfg)
    files_before = snapshot(folder)

    out = overlay_campaign(cfg, folder)

    assert cfg == before
    assert out is not cfg
    assert out == expect(before)
    assert snapshot(folder) == files_before
    if text in (PARTY, PARTY_AND_SECRETS):
        assert list(out["party"].items()) == [("Zed", "Z"), ("Ann", "Elf")]
    assert "hf_token" not in out


REFUSED_PARTY_FILES = [
    pytest.param("party = 3\n", id="party-is-not-a-table"),
    pytest.param('[party]\n"Zed" = 5\n', id="a-character-is-not-text"),
    pytest.param('[party.Zed]\nx = "y"\n', id="a-player-is-a-nested-table"),
    pytest.param('[party]\n"" = "DM"\n', id="a-player-name-is-empty"),
    pytest.param('[party]\n"  " = "DM"\n', id="a-player-name-is-blank"),
    pytest.param(PARTY.replace("= 4", '= "4"'), id="a-good-party-does-not-excuse-a-bad-final"),
    pytest.param("[party", id="toml-syntax-error"),
]


@pytest.mark.parametrize("text", REFUSED_PARTY_FILES)
def test_overlay_campaign_refuses_an_unusable_party_or_final_with_the_one_plain_message(tmp_path, text):
    from core.campaign import CampaignFileError, overlay_campaign
    folder = tmp_path / "camp"
    folder.mkdir()
    put(text)(folder)
    cfg = dm_cfg()
    before = copy.deepcopy(cfg)
    with pytest.raises(CampaignFileError) as caught:
        overlay_campaign(cfg, folder)
    assert caught.value.kind == "campaign_file_unusable"
    assert str(caught.value) == msg_campaign(str(folder / "campaign.toml"))
    assert cfg == before
