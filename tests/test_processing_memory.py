import pytest
from memory_select_fakes import HEADING, UNREADABLE, break_memory, lord_vael, write_store
from processing_fakes import Rig


def session(root):
    rig = Rig(root)
    rig.session_dir.joinpath("session_notes.md").write_text("Lord Vael is here.", encoding="utf-8")
    write_store(rig.root, [lord_vael()])
    return rig


def for_ai_of(rig, **options):
    processor = rig.processor(**options)
    processor.run()
    return processor, rig.text("for_ai.md")


def memory_is_off_unless_asked_for(tmp_path):
    _, plain = for_ai_of(session(tmp_path / "plain"), campaign_dir=tmp_path / "plain")
    assert HEADING not in plain
    assert "**Lord Vael**" not in plain
    _, asked = for_ai_of(session(tmp_path / "asked"), campaign_dir=tmp_path / "asked", with_memory=True)
    assert HEADING in asked
    assert "- **Lord Vael** (person, NPC)" in asked.splitlines()


def an_unusable_store_does_not_stop_the_run(tmp_path):
    from core.handoff import MEMORY_SO_FAR_INTRO
    rig = session(tmp_path)
    break_memory(rig.root)
    processor, text = for_ai_of(rig, campaign_dir=rig.root, with_memory=True)
    assert processor.state == "done"
    assert HEADING + "\n\n" + MEMORY_SO_FAR_INTRO + "\n\n" + UNREADABLE in text


def memory_without_a_campaign_is_refused_at_construction(tmp_path):
    rig = session(tmp_path)
    with pytest.raises(ValueError):
        rig.processor(with_memory=True)


@pytest.mark.parametrize("scenario", [
    pytest.param(memory_is_off_unless_asked_for, id="the-command-line-default-adds-no-memory-part"),
    pytest.param(an_unusable_store_does_not_stop_the_run, id="an-unusable-store-is-left-out-and-the-run-is-done"),
    pytest.param(memory_without_a_campaign_is_refused_at_construction, id="memory-needs-a-campaign-folder"),
])
def test_the_processor_adds_the_memory_part_only_when_asked_and_survives_an_unusable_store(
        tmp_path, scenario):
    scenario(tmp_path)
