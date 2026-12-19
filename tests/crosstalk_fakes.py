"""Words, turns, the speakers table and the render call shared by the crosstalk and flicker tests."""
import core.handoff as handoff
import core.transcript as transcript


def person(name, character=None, placeholder="Speaker 1"):
    row = {"name": name, "placeholder": placeholder}
    if character is not None:
        row["character"] = character
    return row


SP = {"S0": person("Jordan"), "S1": person("Brittany", placeholder="Speaker 2"),
      "S2": person("Anthony", placeholder="Speaker 3"), "S3": person("-", placeholder="Speaker 4"),
      "S5": person("Jordan", placeholder="Speaker 6")}

BASE_TURNS = [[0, 3, "S0"], [3.2, 3.9, "S1"], [4.0, 7.0, "S0"]]
BASE_HEAD = [(0.5, 0.8, "I"), (1.0, 1.4, "draw"), (2.0, 2.5, "my")]
BASE_TAIL = [(4.2, 4.5, "and"), (4.6, 5.0, "swing")]


def w(start, end, text):
    return {"start": start, "end": end, "word": " " + text}


def words_of(*specs):
    return [w(*s) for s in specs]


def mic(start, end, text):
    return {"start": start, "end": end, "speaker": handoff.MIC, "text": text}


def render(words, turns, speakers=None, mic_utts=()):
    """(rows, markdown) the way a session renders: the table words through `table_utterances`."""
    speakers = SP if speakers is None else speakers
    table = transcript.table_utterances(words, turns, speakers)
    return handoff.build_transcript("s", list(mic_utts), table, speakers, "Quinn")


def rows_of(words, turns, speakers=None, mic_utts=()):
    return render(words, turns, speakers, mic_utts)[0]


def seen(rows):
    return [(r["speaker"], r["text"]) for r in rows]


def tag(*names):
    return "[crosstalk: " + ", ".join(names) + "]"


def bounds(*words):
    return round(words[0]["start"], 2), round(words[-1]["end"], 2)


def limits():
    return (transcript.CROSSTALK_MIN_SECONDS, transcript.CROSSTALK_JOIN_SECONDS,
            transcript.FLICKER_MAX_WORDS)



OWNER_TURNS = [[30, 34, "S1"], [31, 37, "S0"], [33, 39, "S2"]]
OWNER_WORDS = words_of(
    (30.2, 30.5, "am"), (30.7, 31.1, "I"),
    (31.2, 31.5, "still"), (31.6, 31.8, "oh"), (32.0, 32.4, "face"), (32.5, 32.8, "yeah"),
    (33.1, 33.4, "down"), (33.5, 33.9, "she's"), (34.5, 34.8, "out"), (35.0, 35.2, "of"),
    (35.3, 35.5, "the"), (35.6, 36.0, "frog"), (36.2, 36.6, "right"),
    (36.8, 37.6, "hurl"), (38.0, 38.4, "through"), (38.5, 38.9, "hell"))
