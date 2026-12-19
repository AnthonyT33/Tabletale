import json

import pytest
from processing_fakes import Rig, speaker_row, stages
from voice_fakes import GRIMBLE_VOICE, break_store, entity_bytes, mv_camp, voice_of, write_mv

from core.memory_store import CampaignMemoryError

RENDER_DONE = ("stage", "render", "done")


def character_session(rig):
    rig.seed()
    rows = {"SPEAKER_00": speaker_row("", "Speaker 1"),
            "SPEAKER_01": {**speaker_row("Dave", "Speaker 2"), "character": "Grimble",
                           "character_id": "person-grimble"}}
    (rig.session_dir / "speakers.json").write_text(json.dumps(rows), encoding="utf-8")


def notices(rig):
    return [e for e in rig.log if e[0] == "notice"]


def test_a_relabel_in_the_app_links_the_character_voice_to_its_person_before_the_run_is_done(tmp_path):
    rig = Rig(tmp_path)
    character_session(rig)
    camp = mv_camp(tmp_path)

    rig.processor(campaign_dir=camp).run(relabel=True)

    assert voice_of(camp, "person-grimble") == GRIMBLE_VOICE
    assert stages(rig.log)[-2:] == [("stage", "render", "started"), RENDER_DONE]
    assert GRIMBLE_VOICE in json.loads(rig.voiceprints.read_text(encoding="utf-8"))


def plain_run_does_not_link(rig, camp):
    rig.processor(campaign_dir=camp).run()
    assert voice_of(camp, "person-grimble") == ""


def relabel_without_a_campaign_does_not_link(rig, camp):
    write_mv(rig.root)
    before = {i: entity_bytes(rig.root, i) for i in ("person-grimble", "person-zook")}
    rig.run(relabel=True)
    assert {i: entity_bytes(rig.root, i) for i in before} == before
    assert voice_of(camp, "person-grimble") == ""


def a_failed_link_keeps_the_rendered_files_and_a_second_run_finishes_the_link(rig, camp):
    from core.processing import ProcessingError
    bad = break_store(camp)
    with pytest.raises(ProcessingError) as caught:
        rig.processor(campaign_dir=camp).run(relabel=True)

    assert caught.value.kind == "voice_link_failed"
    assert isinstance(caught.value.__cause__, CampaignMemoryError)
    assert "memory" in str(caught.value)
    assert GRIMBLE_VOICE in json.loads(rig.voiceprints.read_text(encoding="utf-8"))
    assert rig.read_json("speakers.json")["SPEAKER_01"]["saved_voiceprint"] == GRIMBLE_VOICE
    assert "Grimble (Dave)" in rig.text("transcript.md")
    assert "Grimble (Dave)" in rig.text("for_ai.md")
    assert RENDER_DONE not in rig.log

    bad.unlink()
    settled = rig.voiceprints.read_bytes()
    rig.log.clear()
    rig.processor(campaign_dir=camp).run(relabel=True)
    assert rig.voiceprints.read_bytes() == settled
    assert [n for n in notices(rig) if n[1] == "voiceprints_saved"] == []
    assert voice_of(camp, "person-grimble") == GRIMBLE_VOICE


def a_failed_entity_write_is_a_link_error_too(rig, camp):
    from core.processing import ProcessingError

    def fail(path, text):
        raise OSError("disk full")
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr("core.memory_voice.atomic_write_text", fail)
        with pytest.raises(ProcessingError) as caught:
            rig.processor(campaign_dir=camp).run(relabel=True)

    assert caught.value.kind == "voice_link_failed"
    assert isinstance(caught.value.__cause__, OSError)
    assert voice_of(camp, "person-grimble") == ""
    assert RENDER_DONE not in rig.log


@pytest.mark.parametrize("scenario", [
    pytest.param(plain_run_does_not_link, id="a-a-plain-run-never-links"),
    pytest.param(relabel_without_a_campaign_does_not_link, id="b-no-campaign-dir-no-link"),
    pytest.param(a_failed_link_keeps_the_rendered_files_and_a_second_run_finishes_the_link,
                 id="c-a-failed-link-is-an-error-and-save-again-finishes-it"),
    pytest.param(a_failed_entity_write_is_a_link_error_too, id="d-an-unwritable-entity-file-is-a-link-error"),
])
def test_the_link_runs_only_on_a_relabel_given_a_campaign_and_a_failure_ends_the_run_in_error(
        tmp_path, scenario):
    rig = Rig(tmp_path)
    character_session(rig)
    camp = mv_camp(tmp_path)
    scenario(rig, camp)
