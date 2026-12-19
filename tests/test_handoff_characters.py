import json

from processing_fakes import Rig, speaker_row
from voice_fakes import GRIMBLE_VOICE, char_row

from core.handoff import build_transcript

NOTE = ("A speaker written as Character (Player) is that player talking in that character's voice.")


def utt(start, speaker, text):
    return {"start": start, "end": start + 1.0, "speaker": speaker, "text": text}


def test_a_character_voice_reads_as_character_then_player_and_never_merges_with_the_players_own_rows():
    speakers = {
        "L0": char_row("Dave", placeholder="Speaker 1"),
        "L1": char_row("Dave", "Grimble", placeholder="Speaker 2"),
        "L2": char_row("-", "X", placeholder="Speaker 3"),
        "L3": char_row("", "Y", placeholder="Speaker 4"),
    }
    table = [utt(0, "L1", "a"), utt(1, "L1", "b"), utt(2, "L0", "c"), utt(2.5, "L2", "z"),
             utt(3, "L1", "d"), utt(9, "L3", "e")]

    rows, markdown = build_transcript("S", [], table, speakers, "Me")

    assert rows == [
        {"start": 0, "end": 2.0, "speaker": "Grimble (Dave)", "text": "a b", "player": "Dave",
         "character": "Grimble"},
        {"start": 2, "end": 3.0, "speaker": "Dave", "text": "c"},
        {"start": 3, "end": 4.0, "speaker": "Grimble (Dave)", "text": "d", "player": "Dave",
         "character": "Grimble"},
        {"start": 9, "end": 10.0, "speaker": "Speaker 4", "text": "e"},
    ]
    assert list(rows[0]) == ["start", "end", "speaker", "text", "player", "character"]
    assert markdown.startswith(
        "# Session transcript: S\n\nSpeakers: Me, Dave, Grimble (Dave), Speaker 4\n\n" + NOTE
        + "\n\n[00:00:00] **Grimble (Dave):** a b\n")


def test_a_relabelled_character_voice_is_saved_apart_and_reaches_the_transcript_and_the_hand_off(tmp_path):
    rig = Rig(tmp_path)
    rig.seed()
    rig.voiceprints.unlink()
    rows = {"SPEAKER_00": speaker_row("", "Speaker 1"),
            "SPEAKER_01": {**speaker_row("Dave", "Speaker 2"), "character": "Grimble",
                           "character_id": ""}}
    (rig.session_dir / "speakers.json").write_text(json.dumps(rows), encoding="utf-8")

    rig.run(relabel=True)

    prints = json.loads(rig.voiceprints.read_text(encoding="utf-8"))
    assert list(prints) == [GRIMBLE_VOICE]
    assert (prints[GRIMBLE_VOICE]["player"], prints[GRIMBLE_VOICE]["character"]) == ("Dave", "Grimble")
    handoff = rig.text("for_ai.md")
    assert "**Grimble (Dave):**" in handoff
    assert handoff.count(NOTE) == 1
    spoken = [r for r in rig.read_json("transcript.json") if r["speaker"] == "Grimble (Dave)"]
    assert spoken
    assert all((r["player"], r["character"]) == ("Dave", "Grimble") for r in spoken)
    assert all("player" not in r for r in rig.read_json("transcript.json") if r not in spoken)
