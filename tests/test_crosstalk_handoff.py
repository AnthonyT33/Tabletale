import json

import pytest
from crosstalk_fakes import OWNER_TURNS, OWNER_WORDS, SP, limits, person, render
from handoff_fakes import PARTY, HandoffRig
from processing_fakes import CENTROIDS, LABELS, Rig, dump, seg, snapshot, speaker_row, word
from viewer_fakes import ViewerRig, message

import core.handoff as handoff
from core.handoff_files import handoff_text

OWNER_LINE = "[00:00:31] **{tag}** still oh face yeah down she's out of the frog right"


def owner_markdown(cast, notes, third):
    lines = ["# Session transcript: s", "", f"Speakers: {cast}", ""]
    for note in notes:
        lines += [note, ""]
    lines += ["[00:00:30] **Brittany:** am I",
              OWNER_LINE.format(tag=f"[crosstalk: Brittany, Jordan, {third}]"),
              f"[00:00:36] **{third}:** hurl through hell"]
    return "\n".join(lines) + "\n"


def test_the_markdown_names_the_crosstalk_after_the_cast_with_the_note_once_before_the_lines():
    _, markdown = render(OWNER_WORDS, OWNER_TURNS)

    assert markdown == owner_markdown("Quinn, Anthony, Brittany, Jordan", [handoff.CROSSTALK_NOTE], "Anthony")


def test_the_crosstalk_note_comes_after_the_character_voice_note_and_the_line_names_the_character():
    speakers = {**SP, "S2": person("Anthony", "Vex", "Speaker 3")}

    rows, markdown = render(OWNER_WORDS, OWNER_TURNS, speakers)

    assert markdown == owner_markdown(
        "Quinn, Brittany, Jordan, Vex (Anthony)",
        [handoff.CHARACTER_VOICE_NOTE, handoff.CROSSTALK_NOTE], "Vex (Anthony)")
    assert rows[1]["crosstalk"] == ["Brittany", "Jordan", "Vex (Anthony)"]


def test_the_crosstalk_note_marks_the_line_and_names_no_assistant():
    note = handoff.CROSSTALK_NOTE

    assert "[crosstalk:" in note
    assert [n for n in ("claude", "chatgpt", "gemini") if n in note.casefold()] == []


def overlap_parts():
    length = 2 * limits()[0]
    start = 24.0
    words = [word(21.0, 21.4, " then"),
             word(start + 0.1 * length, start + 0.3 * length, " we"),
             word(start + 0.4 * length, start + 0.6 * length, " all"),
             word(start + 0.7 * length, start + 0.9 * length, " shout"),
             word(start + length + 1.0, start + length + 1.4, " later")]
    short = 0.7 * limits()[0]
    brief = start + length + 2.0
    words.append(word(brief + 0.1 * short, brief + 0.5 * short, " ok"))
    turns = [[20.0, start + length, "SPEAKER_00"], [start, start + length + 4.0, "SPEAKER_01"],
             [brief, brief + short, "SPEAKER_00"]]
    return words, turns


def line_for(names):
    return f"[00:00:24] **[crosstalk: {names}]** we all shout"


def fresh_rig(tmp_path):
    words, turns = overlap_parts()
    segments = [seg(21.0, words[-1].end, " then we all shout later ok", words)]
    rig = Rig(tmp_path, game_segments=segments, diarization=(turns, LABELS, CENTROIDS))
    rig.run()
    return rig


def after_transcript(text):
    return text.split("# 4. Transcript\n", 1)[1]


def test_a_plain_run_on_a_session_with_a_two_second_overlap_shows_the_crosstalk_in_all_three_files(tmp_path):
    rig = fresh_rig(tmp_path)
    line = line_for("Speaker 1, Speaker 2")

    markdown = rig.text("transcript.md")
    assert markdown.splitlines().count(line) == 1
    assert markdown.count(handoff.CROSSTALK_NOTE) == 1
    crosstalk = [r for r in rig.read_json("transcript.json") if "crosstalk" in r]
    assert [list(r) for r in crosstalk] == [["start", "end", "speaker", "text", "crosstalk"]]
    assert crosstalk[0]["crosstalk"] == ["Speaker 1", "Speaker 2"]
    rows = rig.read_json("transcript.json")
    assert ("Speaker 1", "ok") in [(r["speaker"], r["text"]) for r in rows]
    assert all(set(r) <= {"start", "end", "speaker", "text", "player", "character", "crosstalk"}
               for r in rows)
    section = after_transcript(rig.text("for_ai.md"))
    assert section.splitlines().count(line) == 1
    assert section.count(handoff.CROSSTALK_NOTE) == 1
    assert rig.text("for_ai.md").count(handoff.CROSSTALK_NOTE) == 1


def test_the_hand_off_text_built_from_the_rendered_transcript_carries_the_line_and_note_once(tmp_path):
    rig = fresh_rig(tmp_path / "session")
    hand = HandoffRig(tmp_path / "hand")
    (hand.session / "transcript.md").write_text(rig.text("transcript.md"), encoding="utf-8")

    text = handoff_text(hand.session, hand.campaign, hand.app, PARTY)

    assert text.splitlines().count(line_for("Speaker 1, Speaker 2")) == 1
    assert text.count(handoff.CROSSTALK_NOTE) == 1


DELETED = {"chunks": {"mic": [], "table": []}, "raw_audio": "deleted"}
WORK_FILES = ["work/table_words.json", "work/diarization.json", "work/mic_segments.json"]


def old_session(rig):
    words, turns = overlap_parts()
    rig.seed(diarization=(turns, LABELS, CENTROIDS))
    dump(rig.work / "table_words.json",
         [{"start": x.start, "end": x.end, "word": x.word} for x in words])
    names = {"SPEAKER_00": speaker_row("Jordan", "Speaker 1"), "SPEAKER_01": speaker_row("Brittany", "Speaker 2")}
    (rig.session_dir / "speakers.json").write_text(json.dumps(names), encoding="utf-8")
    (rig.session_dir / "transcript.md").write_text("OLD", encoding="utf-8")


@pytest.mark.parametrize("run_kwargs, deleted", [
    pytest.param({}, False, id="plain-run"),
    pytest.param({"relabel": True}, False, id="relabel-run"),
    pytest.param({}, True, id="plain-run-after-the-recording-was-deleted"),
])
def test_an_old_session_gets_the_new_render_from_its_caches_without_an_engine_or_a_cache_rewrite(
        tmp_path, run_kwargs, deleted):
    rig = Rig(tmp_path)
    old_session(rig)
    if deleted:
        (rig.session_dir / "manifest.json").write_text(json.dumps(DELETED), encoding="utf-8")
    before = {name: snapshot(rig.session_dir)[name] for name in WORK_FILES}

    rig.run(**run_kwargs)

    assert line_for("Jordan, Brittany") in rig.text("transcript.md").splitlines()
    assert not [e for e in rig.log if e[0] in ("load_whisper", "diarize")]
    assert {name: snapshot(rig.session_dir)[name] for name in WORK_FILES} == before


def test_the_viewer_lists_the_crosstalk_line_in_its_usual_format_and_finds_its_words(tmp_path):
    rig = fresh_rig(tmp_path / "session")
    viewer = ViewerRig(tmp_path / "viewer", rows=rig.read_json("transcript.json"))
    vm = viewer.vm()
    expected = message("viewer_line", time="00:00:24", speaker="[crosstalk: Speaker 1, Speaker 2]",
                       text="we all shout")

    assert expected in vm.state().lines
    vm.set_query("shout")
    state = vm.state()
    assert [state.lines[i] for i in state.matches] == [expected]
