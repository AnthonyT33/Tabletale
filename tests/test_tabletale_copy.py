import tomllib
from pathlib import Path

from wizard_fakes import build_wizard

REPO_ROOT = Path(__file__).resolve().parent.parent
GLOSSARY = ("A tabletop role-playing game on Roll20. Dungeon Master, initiative, saving throw, d20, "
            "hit points, armor class.")
SENTENCE_ONE_START = "You are the campaign scribe for our tabletop RPG group."
BANNED = ("d&d", "dungeons & dragons", "dnd")


def all_display_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from all_display_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from all_display_strings(item)


def test_the_welcome_page_of_a_first_run_describes_tabletop_rpg_sessions_and_never_says_dnd(tmp_path):
    state = build_wizard(tmp_path, "first_run", step=None).vm.tick()
    assert state.step == "welcome"
    assert "tabletop RPG sessions" in state.body
    assert "D&D" not in state.body


def test_no_text_table_in_the_messages_module_names_dnd_or_dungeons_and_dragons():
    import app.messages as messages
    tables = {name: value for name, value in vars(messages).items()
              if isinstance(value, dict) and not name.startswith("_")}
    strings = [text for table in tables.values() for text in all_display_strings(table)]
    assert {"MESSAGES", "WIZARD_PAGES"} <= set(tables)
    assert len(strings) > 100
    offenders = sorted(text[:60] for text in strings if any(word in text.casefold() for word in BANNED))
    assert offenders == []


def test_a_fresh_campaign_page_starts_with_no_names_and_the_default_glossary_matches_config_toml(tmp_path):
    from core.campaign import DEFAULT_GLOSSARY
    state = build_wizard(tmp_path, "one", "campaign").vm.tick()
    assert state.glossary == ""
    assert DEFAULT_GLOSSARY == GLOSSARY
    assert "Dungeons & Dragons" not in DEFAULT_GLOSSARY
    config = tomllib.loads((REPO_ROOT / "config.toml").read_text(encoding="utf-8"))
    assert config["final"]["initial_prompt"] == GLOSSARY


def test_the_shipped_summary_prompt_opens_with_the_tabletop_sentence_and_never_says_dungeons_and_dragons():
    text = (REPO_ROOT / "summary_prompt.md").read_text(encoding="utf-8")
    assert text.startswith(SENTENCE_ONE_START)
    assert "Dungeons & Dragons" not in text


def test_a_handoff_built_from_a_campaign_without_a_prompt_override_says_tabletop_rpg_group(tmp_path):
    from core.handoff_files import handoff_text
    campaign = tmp_path / "Camp"
    session = campaign / "sessions" / "s1"
    session.mkdir(parents=True)
    (session / "transcript.md").write_text("# T\n", encoding="utf-8")

    text = handoff_text(session, campaign, REPO_ROOT, {})

    assert SENTENCE_ONE_START in text
    assert "Dungeons & Dragons" not in text
