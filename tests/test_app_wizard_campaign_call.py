import dataclasses
import string

import pytest
from test_app_wizard_campaign import campaign_rig, done, fill, msg, raw_settings, toml_at, two_rig
from wizard_fakes import build_wizard

FOUR = [("Quinn", "Dungeon Master"), ("Dave", "Thorin"), ("Erin", "Aurora"), ("Zoë", "")]


def default_glossary():
    from core.campaign import DEFAULT_GLOSSARY
    return DEFAULT_GLOSSARY


def quoted(text):
    return '"' + text + '"'


def test_entering_the_page_shows_the_default_count_and_an_empty_glossary_and_writes_nothing(
        tmp_path):
    state = campaign_rig(tmp_path).vm.tick()
    assert state.step == "campaign"
    assert state.on_call == "1"
    assert state.glossary == ""
    assert list(tmp_path.iterdir()) == []

    elsewhere = build_wizard(tmp_path / "other", "all", "welcome").vm.tick()
    assert elsewhere.step == "welcome"
    assert (elsewhere.on_call, elsewhere.glossary) == ("", "")


def test_the_default_count_follows_the_named_rows_until_typed_then_keeps_exactly_what_was_typed(
        tmp_path):
    vm = campaign_rig(tmp_path).vm

    def shown():
        return vm.tick().on_call

    assert shown() == "1"
    vm.set_player(0, "Quinn", "DM")
    assert shown() == "1"
    vm.add_player()
    vm.set_player(1, "Dave", "Thorin")
    assert shown() == "1"
    vm.add_player()
    vm.set_player(2, "Erin", "")
    assert shown() == "2"
    vm.add_player()
    assert shown() == "2"
    vm.set_player(3, "", "Aurora")
    assert shown() == "2"
    vm.set_player(3, "  ", "")
    assert shown() == "2"
    vm.set_player(3, "Zoë", "")
    assert shown() == "3"
    vm.set_on_call(" 5 ")
    assert shown() == " 5 "
    vm.add_player()
    vm.set_player(4, "Finn", "")
    assert shown() == " 5 "
    vm.set_on_call("")
    assert shown() == ""
    vm.remove_player(4)
    assert shown() == ""

    vm.set_glossary("Strahd\tIreena ")
    assert vm.tick().glossary == "Strahd\tIreena "
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_the_new_setters_refuse_text_that_is_not_a_string_only_on_the_page_and_back_keeps_the_edits(
        tmp_path):
    vm = campaign_rig(tmp_path).vm
    for call in (lambda: vm.set_on_call(5), lambda: vm.set_on_call(None),
                 lambda: vm.set_glossary(5)):
        with pytest.raises(ValueError):
            call()
    state = vm.tick()
    assert (state.on_call, state.glossary) == ("1", "")

    rig = two_rig(tmp_path / "two")
    vm = rig.vm
    assert vm.tick().step == "create_token"
    vm.set_on_call("9")
    vm.set_glossary("x")
    vm.set_on_call(5)
    off = vm.tick()
    assert (off.step, off.on_call, off.glossary) == ("create_token", "", "")

    vm.go_next()
    state = vm.tick()
    assert (state.step, state.on_call, state.glossary) == ("campaign", "1", "")

    vm.set_on_call("4")
    vm.set_glossary("Ireena")
    vm.go_back()
    assert vm.tick().step == "create_token"
    vm.go_next()
    state = vm.tick()
    assert (state.step, state.on_call, state.glossary) == ("campaign", "4", "Ireena")

    fill(vm, [("Quinn", "DM")], name="Strahd")
    vm.go_next()
    assert vm.tick().finished is True
    assert toml_at(tmp_path / "two" / "Data" / "Strahd" / "campaign.toml")["final"] == {
        "num_table_speakers": 4, "initial_prompt": default_glossary() + " Ireena"}
    vm.set_on_call(5)
    vm.set_glossary(5)


@pytest.mark.parametrize("case", [
    pytest.param("a", id="a-untouched-saves-the-default-count-and-glossary"),
    pytest.param("b", id="b-typed-count-and-glossary-are-cleaned-and-saved"),
    pytest.param("c", id="c-an-existing-campaign-file-is-replaced-whole"),
])
def test_next_saves_the_count_and_the_folded_glossary_in_a_final_table_and_keeps_them_out_of_settings(
        tmp_path, case):
    from core.campaign import party_toml
    rig = campaign_rig(tmp_path)
    target = tmp_path / "Data" / "Strahd" / "campaign.toml"
    if case == "c":
        target.parent.mkdir(parents=True)
        target.write_text('[final]\nnum_table_speakers = 9\ninitial_prompt = "old"\n',
                          encoding="utf-8")
    fill(rig.vm, FOUR, name="Strahd")
    if case == "b":
        rig.vm.set_on_call(" 04 ")
        rig.vm.set_glossary("  Strahd von Zarovich,\tIreena\nBarovia  ")
    if case == "c":
        rig.vm.set_glossary("   ")
    rig.vm.go_next()

    state = rig.vm.tick()
    assert state.finished is True
    assert state.campaign_notice == ""
    assert "campaign" in done(rig.settings_dir)
    if case == "a":
        assert target.read_text(encoding="utf-8") == (
            party_toml({"Quinn": "Dungeon Master", "Dave": "Thorin", "Erin": "Aurora", "Zoë": ""})
            + "\n[final]\nnum_table_speakers = 3\ninitial_prompt = "
            + quoted(default_glossary()) + "\n")
    if case == "b":
        assert toml_at(target)["final"] == {
            "num_table_speakers": 4,
            "initial_prompt": default_glossary() + " Strahd von Zarovich, Ireena Barovia"}
        settings_text = raw_settings(rig.settings_dir).decode("utf-8")
        assert not any(word in settings_text for word in ("Zarovich", "Ireena", "Barovia"))
    if case == "c":
        saved = toml_at(target)
        assert saved["final"] == {"num_table_speakers": 3, "initial_prompt": default_glossary()}
        assert len(saved["party"]) == 4


TWO = [("Quinn", "DM"), ("Dave", "T")]


@pytest.mark.parametrize("name, rows, typed, key, fields", [
    pytest.param("Strahd", TWO, "", "on_call_invalid", {}, id="1-blank-count"),
    pytest.param("Strahd", TWO, "0", "on_call_invalid", {}, id="2-zero"),
    pytest.param("Strahd", TWO, "-2", "on_call_invalid", {}, id="3-negative"),
    pytest.param("Strahd", TWO, "2.5", "on_call_invalid", {}, id="4-decimal"),
    pytest.param("Strahd", TWO, "+3", "on_call_invalid", {}, id="5-plus-sign"),
    pytest.param("Strahd", TWO, "３", "on_call_invalid", {}, id="6-full-width-digit"),
    pytest.param("", TWO, "0", "campaign_empty", {}, id="7-name-checked-before-count"),
    pytest.param("Strahd", [("Dave", "T"), (" dave ", "A")], "0", "players_duplicate",
                 {"name": "Dave"}, id="8-players-checked-before-count"),
])
def test_a_refused_count_creates_nothing_keeps_the_page_and_a_corrected_count_then_finishes(
        tmp_path, name, rows, typed, key, fields):
    data = tmp_path / "Data"
    data.mkdir()
    rig = campaign_rig(tmp_path, seed={"wizard_done": ["welcome"]})
    vm = rig.vm
    before = raw_settings(rig.settings_dir)
    fill(vm, rows, name=name)
    vm.set_on_call(typed)
    vm.go_next()

    state = vm.tick()
    assert state.finished is False
    assert state.notice == ""
    assert state.campaign_notice == msg(key, **fields)
    assert "campaign" not in done(rig.settings_dir)
    assert raw_settings(rig.settings_dir) == before
    assert list(data.iterdir()) == []
    assert state.on_call == typed

    fill(vm, TWO, name="Strahd")
    vm.set_on_call(" 2 ")
    vm.go_next()
    assert vm.tick().finished is True
    assert toml_at(data / "Strahd" / "campaign.toml")["final"]["num_table_speakers"] == 2


@pytest.mark.parametrize("make", [
    pytest.param(lambda p: campaign_rig(p), id="a-setup-add-a-campaign"),
    pytest.param(lambda p: two_rig(p), id="b-first-run-advanced-to-the-campaign-step"),
])
def test_the_campaign_page_first_shows_an_empty_names_box_and_no_field_holds_the_default(
        tmp_path, make):
    rig = make(tmp_path)
    if rig.vm.tick().step != "campaign":
        rig.vm.go_next()
    state = rig.vm.tick()
    assert state.step == "campaign"
    assert state.glossary == ""
    texts = [getattr(state, f.name) for f in dataclasses.fields(state)
             if isinstance(getattr(state, f.name), str)]
    assert texts
    assert [t for t in texts if default_glossary() in t] == []


@pytest.mark.parametrize("count, refusals", [
    pytest.param("2", ["glossary_too_long"], id="a-valid-count-and-a-401-character-list"),
    pytest.param("0", ["on_call_invalid", "glossary_too_long"], id="b-the-call-size-is-checked-first"),
])
def test_a_names_list_over_400_characters_is_refused_last_without_writing_or_clearing_the_box(
        tmp_path, count, refusals):
    data = tmp_path / "Data"
    data.mkdir()
    rig = campaign_rig(tmp_path, seed={"wizard_done": ["welcome"]})
    vm = rig.vm
    before = raw_settings(rig.settings_dir)
    fill(vm, TWO, name="Strahd")
    vm.set_on_call(count)
    vm.set_glossary("x" * 401)

    for key in refusals:
        vm.go_next()
        state = vm.tick()
        assert state.campaign_notice == msg(key)
        assert state.finished is False
        assert state.step == "campaign"
        assert "campaign" not in done(rig.settings_dir)
        assert raw_settings(rig.settings_dir) == before
        assert list(data.iterdir()) == []
        assert state.glossary == "x" * 401
        vm.set_on_call("2")

    vm.set_glossary("x" * 400)
    vm.go_next()
    assert vm.tick().finished is True
    assert toml_at(data / "Strahd" / "campaign.toml")["final"]["initial_prompt"] == (
        default_glossary() + " " + "x" * 400)


def test_the_too_long_message_has_no_fields_and_names_the_400_character_limit():
    from app.messages import MESSAGES
    from core.campaign import GLOSSARY_LIMIT
    assert GLOSSARY_LIMIT == 400
    text = MESSAGES["glossary_too_long"]
    assert not {n for _, n, _, _ in string.Formatter().parse(text) if n is not None}
    assert str(GLOSSARY_LIMIT) in text


def test_the_on_call_message_and_page_text_are_pinned_and_name_no_assistant():
    from app.messages import MESSAGES, WIZARD_PAGES
    text = MESSAGES["on_call_invalid"]
    assert not {n for _, n, _, _ in string.Formatter().parse(text) if n is not None}
    assert text == ("Type how many other people are on the voice call as a whole number, such as "
                    "4. Don't count yourself.")
    body = WIZARD_PAGES["campaign"][1]
    assert len(body) <= 300
    assert "Dungeon Master" in body
    assert "not counting you" in body
    assert "Names to spell right" not in body
    assert "prompt" not in body.casefold()
    texts = list(MESSAGES.values()) + [t for pair in WIZARD_PAGES.values() for t in pair]
    assert not [t for t in texts if "claude" in t.casefold()]
