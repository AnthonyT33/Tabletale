"""The wording for how many voices a speaker run found and looked for, and for the DM's voice sample result; no Qt."""
from app.messages import MESSAGES
from core.speaker_count import split_offer

SOURCE_KEYS = {"campaign": "voices_from_campaign", "session": "voices_from_session",
               "resplit": "voices_from_resplit"}


def range_text(found, low, high):
    """(text, off): `off` is True when `found` is outside the looked-for range. A range of (0, 0) means no count."""
    if high == 0:
        return MESSAGES["voices_no_count"].format(found=found), False
    if found < low:
        return MESSAGES["voices_below"].format(found=found, low=low, high=high), True
    if found > high:
        return MESSAGES["voices_above"].format(found=found, high=high), True
    return MESSAGES["voices_in_range"].format(found=found, low=low, high=high), False


def voices_text(run, naming=False):
    """(voices line, alert) for a SpeakerRun; `naming` adds the pointer to Re-split when the count is outside the range."""
    if run.found is None:
        return MESSAGES["voices_unknown"], False
    if run.requested is None:
        return MESSAGES["voices_found"].format(found=run.found), bool(run.notes)
    text, off = range_text(run.found, run.requested.low, run.requested.high)
    parts = [text]
    if run.requested.high:
        parts.append(MESSAGES[SOURCE_KEYS[run.requested.source]])
    if naming and off:
        parts.append(MESSAGES["voices_naming_hint"])
    return " ".join(parts), off or bool(run.notes)


def notes_text(run):
    """The heading and one engine note per line, or "" when there are none."""
    return "\n".join([MESSAGES["engine_notes_heading"], *run.notes]) if run.notes else ""


SAMPLE_KEYS = {"no_match": "voice_sample_no_match", "no_speech": "voice_sample_no_speech",
               "unreadable": "voice_sample_unreadable_run", "failed": "voice_sample_failed"}


def naming_offer(run, speakers, enabled):
    """The Split further offer for the naming screen, or None when it is not enabled or not warranted."""
    if not enabled:
        return None
    return split_offer(run, {label: row["talk_minutes"] for label, row in speakers.items()})


def split_text(offer, speakers):
    """The line naming the voice that holds most of the talk, or "" when there is no offer."""
    if offer is None:
        return ""
    return MESSAGES["naming_split_line"].format(speaker=speakers[offer.label]["placeholder"], percent=offer.percent)


def sample_text(result, speakers, offered=False):
    """(line, alert) for a session's `SampleResult` or None; only a voice that was named from the sample is no alert.

    A `no_match` result while a split is offered points to Split further instead of the Process tab."""
    if result is None:
        return "", False
    if result.outcome == "matched":
        row = speakers.get(result.label, {})
        speaker = row.get("placeholder", result.label)
        if str(row.get("name", "")).strip().casefold() != result.person.casefold():
            return MESSAGES["voice_sample_matched_renamed"].format(speaker=speaker), False
        return MESSAGES["voice_sample_matched"].format(person=result.person, speaker=speaker), False
    key = "voice_sample_no_match_split" if offered and result.outcome == "no_match" else SAMPLE_KEYS[result.outcome]
    return MESSAGES[key].format(person=result.person), True


def match_text(row, loaded_name, character, label, sample):
    """The caption of a naming card: where its name came from, or that no saved voice matched."""
    if (sample is not None and sample.outcome == "matched" and label == sample.label
            and loaded_name.casefold() == sample.person.casefold()):
        return MESSAGES["naming_matched_sample"]
    sim = row.get("matched_voiceprint")
    if loaded_name in ("", "-") or sim is None:
        return MESSAGES["naming_not_matched"]
    percent = round(100 * min(max(sim, 0), 1))
    if character:
        loaded_name = MESSAGES["naming_character_voice"].format(player=loaded_name, character=character)
    return MESSAGES["naming_matched"].format(name=loaded_name, percent=percent)
