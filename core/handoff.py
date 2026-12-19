"""Transcript rendering and the single hand-off file for the user's AI assistant."""

from core.transcript import FLICKER_MAX_WORDS
from core.voices import row_identity, speaker_display

MIC = "__mic__"
CHARACTER_VOICE_NOTE = ("A speaker written as Character (Player) is that player talking "
                        "in that character's voice.")
CROSSTALK_NOTE = ("A line that starts with [crosstalk: …] is a stretch where the people named talked at the "
                  "same time: its words are not split by speaker, and their order is unreliable.")
FLICKER_GAP = 2.0


def fmt_ts(seconds):
    s = int(max(0, seconds))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _player(speaker_row):
    """The player a voice belongs to: a character voice's player, or a named plain voice's name."""
    ident = row_identity(speaker_row)
    if ident:
        return ident[0]
    name = speaker_row["name"].strip()
    return name if name and name != "-" else None


def _absorbs(prev, mid, nxt):
    """True when the short table row `mid` sits between two rows of one other speaker and should join them."""
    (p, pm), (r, rm), (n, nm) = prev, mid, nxt
    return (pm["table"] and rm["table"] and nm["table"] and not rm["overlap"] and not rm.get("joined")
            and len(r["text"].split()) <= FLICKER_MAX_WORDS
            and p["speaker"] == n["speaker"] != r["speaker"]
            and r["start"] - p["end"] <= FLICKER_GAP and n["start"] - r["end"] <= FLICKER_GAP
            and not (rm["player"] and rm["player"] == pm["player"]))


def build_transcript(session_name, mic_utts, table_utts, speakers, my_name):
    """Merge both tracks into speaker rows; returns (rows, markdown text)."""
    def who(u):
        if u["speaker"] == MIC:
            return my_name, None, None
        s = speakers.get(u["speaker"])
        if not s:
            return "Unknown", None, None
        return speaker_display(s), row_identity(s), _player(s)

    kept = []
    for u in sorted(mic_utts + table_utts, key=lambda u: u["start"]):
        table = u["speaker"] != MIC
        if "crosstalk" in u:
            row = {"start": round(u["start"], 2), "end": round(u["end"], 2), "speaker": u["speaker"],
                   "text": u["text"], "crosstalk": u["crosstalk"]}
            kept.append((row, {"table": False, "overlap": False, "player": None}))
            continue
        name, ident, player = who(u)
        if name == "-":
            continue
        overlap = bool(u.get("overlap"))
        if kept and "crosstalk" not in kept[-1][0] and kept[-1][0]["speaker"] == name \
                and u["start"] - kept[-1][0]["end"] <= 2.0:
            row, tags = kept[-1]
            row["text"] += " " + u["text"]
            row["end"] = u["end"]
            tags["table"] = tags["table"] and table
            tags["overlap"] = tags["overlap"] or overlap
        else:
            row = {"start": round(u["start"], 2), "end": round(u["end"], 2), "speaker": name, "text": u["text"]}
            if ident:
                row.update(player=ident[0], character=ident[1])
            kept.append((row, {"table": table, "overlap": overlap, "player": player}))

    smoothed = []
    for entry in kept:
        if len(smoothed) >= 2 and _absorbs(smoothed[-2], smoothed[-1], entry):
            prev, prev_tags = smoothed[-2]
            prev_tags["joined"] = True
            prev["text"] += " " + smoothed.pop()[0]["text"] + " " + entry[0]["text"]
            prev["end"] = entry[0]["end"]
        else:
            smoothed.append(entry)
    rows = [row for row, _ in smoothed]

    listed = [s for s in speakers.values() if s["name"].strip() != "-"]
    cast = [my_name] + sorted({speaker_display(s) for s in listed} - {my_name})
    lines = [f"# Session transcript: {session_name}", "", f"Speakers: {', '.join(cast)}", ""]
    if any(row_identity(s) for s in listed):
        lines += [CHARACTER_VOICE_NOTE, ""]
    if any("crosstalk" in r for r in rows):
        lines += [CROSSTALK_NOTE, ""]
    for r in rows:
        who = r["speaker"] if "crosstalk" in r else r["speaker"] + ":"
        lines.append(f"[{fmt_ts(r['start'])}] **{who}** {r['text']}")
    return rows, "\n".join(lines) + "\n"


SESSION_NOTES_INTRO = ("Typed during this session, for example copied from the game's text chat. "
                       "Where these notes spell a name, place or item differently from the transcript, "
                       "use the spelling here.")


MEMORY_SO_FAR_INTRO = ("Kept by the app from earlier sessions: the people, places and other entries that this "
                       "session's transcript or notes mention, and the quests still afoot. Use these names when "
                       "you write about them. A fact marked DM only is a secret: keep it out of anything "
                       "meant for the players. The app keeps this part itself, so don't copy it into the "
                       "campaign notes.")


def build_handoff(prompt_text, party, notes_text, session_notes_text, transcript_text, memory_text=None,
                  memory_so_far=None):
    """Instructions + who plays whom + campaign notes + session notes + transcript; either notes arg may be None or empty.

    `memory_text`, when given, goes between the instructions and the party; a non-blank `memory_so_far`
    closes section 2.
    """
    parts = [prompt_text.strip(), ""]
    if memory_text is not None:
        parts += [memory_text.strip(), ""]
    parts += ["# 1. Who plays whom", ""]
    parts += [f"- {player}: {pc}" for player, pc in party.items()] or ["(not filled in; work it out from the transcript)"]
    parts += ["", "# 2. Campaign notes so far", ""]
    parts.append(notes_text.strip() if notes_text and notes_text.strip()
                 else "(none yet: this is the first recorded session)")
    if memory_so_far and memory_so_far.strip():
        parts += ["", "## Campaign memory so far", "", MEMORY_SO_FAR_INTRO, "", memory_so_far.strip()]
    parts += ["", "# 3. Session notes", ""]
    if session_notes_text and session_notes_text.strip():
        parts += [SESSION_NOTES_INTRO, "", session_notes_text.strip()]
    else:
        parts.append("(none for this session)")
    parts += ["", "# 4. Transcript", "", transcript_text]
    return "\n".join(parts)
