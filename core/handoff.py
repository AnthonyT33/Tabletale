"""Transcript rendering and the single hand-off file for Claude."""

MIC = "__mic__"


def fmt_ts(seconds):
    s = int(max(0, seconds))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def build_transcript(session_name, mic_utts, table_utts, speakers, my_name):
    """Merge both tracks into speaker rows; returns (rows, markdown text)."""
    def who(u):
        if u["speaker"] == MIC:
            return my_name
        s = speakers.get(u["speaker"])
        if not s:
            return "Unknown"
        return s["name"].strip() or s["placeholder"]

    rows = []
    for u in sorted(mic_utts + table_utts, key=lambda u: u["start"]):
        name = who(u)
        if name == "-":
            continue
        if rows and rows[-1]["speaker"] == name and u["start"] - rows[-1]["end"] <= 2.0:
            rows[-1]["text"] += " " + u["text"]
            rows[-1]["end"] = u["end"]
        else:
            rows.append({"start": round(u["start"], 2), "end": round(u["end"], 2), "speaker": name, "text": u["text"]})

    cast = [my_name] + sorted({(s["name"].strip() or s["placeholder"]) for s in speakers.values() if s["name"].strip() != "-"})
    lines = [f"# Session transcript: {session_name}", "", f"Speakers: {', '.join(cast)}", ""]
    lines += [f"[{fmt_ts(r['start'])}] **{r['speaker']}:** {r['text']}" for r in rows]
    return rows, "\n".join(lines) + "\n"


def build_for_claude(prompt_text, party, notes_text, transcript_text):
    """Instructions + who plays whom + campaign notes + transcript. notes_text is None when missing."""
    parts = [prompt_text.strip(), "", "# 1. Who plays whom", ""]
    parts += [f"- {player}: {pc}" for player, pc in party.items()] or ["(not filled in; work it out from the transcript)"]
    parts += ["", "# 2. Campaign notes so far", ""]
    parts.append(notes_text.strip() if notes_text and notes_text.strip()
                 else "(none yet: this is the first recorded session)")
    parts += ["", "# 3. Transcript", "", transcript_text]
    return "\n".join(parts)
