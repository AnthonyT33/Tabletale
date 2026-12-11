import subprocess
import sys
from pathlib import Path

from core.transcript import assign_words, group_words

REPO_ROOT = Path(__file__).resolve().parent.parent


def word(start, end, text="x"):
    return {"start": start, "end": end, "word": text}


def test_light_imports_survive_without_heavy_dependencies():
    script = (
        "import sys\n"
        "for m in ('soundfile', 'torch', 'torchaudio', 'faster_whisper', 'ctranslate2',\n"
        "          'pyannote', 'pyaudiowpatch', 'process'):\n"
        "    sys.modules[m] = None\n"
        "import core.transcript, core.naming, core.handoff, common\n"
    )
    result = subprocess.run([sys.executable, "-c", script], cwd=REPO_ROOT,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_no_turns_leaves_every_word_without_a_speaker():
    words = [word(0.0, 0.4), word(0.5, 0.9), word(1.0, 1.4)]
    assert assign_words(words, []) == [None, None, None]
    assert assign_words([], []) == []


def test_shorter_turn_wins_where_turns_overlap():
    turns = [[0, 10, "A"], [4, 6, "B"]]
    words = [word(1.02, 1.3), word(4.62, 4.78), word(8.02, 8.2)]
    assert assign_words(words, turns) == ["A", "B", "A"]


def test_word_in_a_gap_takes_the_nearest_turn_within_one_second():
    turns = [[0, 2, "A"], [10, 12, "B"]]
    words = [word(0.52, 0.8), word(9.42, 9.52)]
    assert assign_words(words, turns) == ["A", "B"]


def test_word_farther_than_one_second_from_any_turn_inherits_the_previous_speaker():
    turns = [[0, 2, "A"], [10, 12, "B"]]
    words = [word(0.52, 0.8), word(8.42, 8.52), word(10.52, 10.8)]
    assert assign_words(words, turns) == ["A", "A", "B"]


def test_leading_word_far_before_the_first_turn_gets_no_speaker():
    turns = [[5, 7, "A"]]
    words = [word(1.02, 1.12), word(5.52, 5.8)]
    assert assign_words(words, turns) == [None, "A"]


def test_words_within_the_gap_merge_into_one_utterance_and_end_extends():
    words = [word(0, 1, " Hello"), word(3.0, 3.5, " there"), word(5.4, 6.0, " friend"),
             word(8.5, 9, " again")]
    assert group_words(words, ["A"] * 4) == [
        {"start": 0, "end": 6.0, "speaker": "A", "text": "Hello there friend"},
        {"start": 8.5, "end": 9, "speaker": "A", "text": "again"},
    ]


def test_speaker_change_splits_and_missing_speakers_become_one_unknown_utterance():
    words = [word(0.0, 0.5, " one"), word(0.6, 1.0, " two"), word(1.1, 1.5, " three"),
             word(1.6, 2.0, " four")]
    utts = group_words(words, ["A", "B", None, None])
    assert [(u["speaker"], u["text"]) for u in utts] == [
        ("A", "one"), ("B", "two"), ("UNKNOWN", "three four")]


def test_whitespace_only_utterances_are_dropped_and_empty_input_gives_empty_output():
    words = [word(0.0, 1.0, " hello"), word(1.1, 1.2, " "), word(1.3, 1.4, "  "),
             word(1.5, 2.0, " bye")]
    utts = group_words(words, ["A", "B", "B", "A"])
    assert [(u["speaker"], u["text"]) for u in utts] == [("A", "hello"), ("A", "bye")]
    assert group_words([], []) == []


def test_gap_argument_controls_when_same_speaker_words_split():
    words = [word(0.0, 1.0, " a"), word(2.0, 3.0, " b")]
    assert len(group_words(words, ["A", "A"], gap=0.5)) == 2
    assert len(group_words(words, ["A", "A"])) == 1
