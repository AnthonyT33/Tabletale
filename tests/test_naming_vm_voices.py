import numpy as np
import pytest
from naming_fakes import NamingRig, message, row
from resplit_fakes import CLUSTERS_NOTE, write_run

FOUR = ["SPEAKER_00", "SPEAKER_01", "SPEAKER_02", "SPEAKER_03"]
TWO = FOUR[:2]
SIX = [*FOUR, "SPEAKER_04", "SPEAKER_05"]


def requested(low, high, source="campaign"):
    return {"min": low, "max": high, "source": source}


def rig_with_voices(root, count):
    speakers = {label: row("", f"Speaker {i + 1}", 1.0, None, f"speakers/{label}.flac")
                for i, label in enumerate(SIX[:count])}
    rig = NamingRig(root, speakers=speakers)
    np.save(rig.work / "embeddings.npy", np.eye(count, dtype=np.float32))
    return rig


@pytest.mark.parametrize("labels, run, voices, alert, notes", [
    pytest.param(FOUR, {"requested": requested(4, 5)},
                 [("voices_in_range", {"found": 4, "low": 4, "high": 5}), ("voices_from_campaign", {})],
                 False, [], id="a-found-inside-the-range"),
    pytest.param(TWO, {"requested": requested(4, 5)},
                 [("voices_below", {"found": 2, "low": 4, "high": 5}), ("voices_from_campaign", {}),
                  ("voices_naming_hint", {})], True, [], id="b-found-fewer-than-asked"),
    pytest.param(FOUR, {}, [("voices_found", {"found": 4})], False, [], id="c-an-old-file-without-a-request"),
    pytest.param(FOUR, {"requested": requested(4, 5), "notes": [CLUSTERS_NOTE]},
                 [("voices_in_range", {"found": 4, "low": 4, "high": 5}), ("voices_from_campaign", {})],
                 True, [CLUSTERS_NOTE], id="d-in-range-but-the-finder-left-a-note"),
    pytest.param(FOUR, {"requested": requested(3, 4, "resplit")},
                 [("voices_in_range", {"found": 4, "low": 3, "high": 4}), ("voices_from_resplit", {})],
                 False, [], id="e-a-re-split-run"),
    pytest.param(SIX, {"requested": requested(4, 5)},
                 [("voices_above", {"found": 6, "high": 5}), ("voices_naming_hint", {})], True, [],
                 id="f-found-more-than-asked"),
    pytest.param(FOUR, {"notes": [CLUSTERS_NOTE]}, [("voices_found", {"found": 4})], True, [CLUSTERS_NOTE],
                 id="g-an-old-file-with-a-stored-note"),
])
def test_the_voices_line_the_alert_and_the_notes_follow_the_stored_run(tmp_path, labels, run, voices, alert,
                                                                       notes):
    rig = rig_with_voices(tmp_path, len(labels))
    write_run(rig.work, labels, requested=run.get("requested"), notes=run.get("notes"))
    parts = [message(key, **fields) for key, fields in voices]

    state = rig.vm().state()

    assert all(part in state.voices for part in parts)
    assert state.voices.startswith(parts[0])
    assert [state.voices.index(part) for part in parts] == sorted(state.voices.index(part) for part in parts)
    if voices[-1][0] == "voices_naming_hint":
        assert state.voices.endswith(parts[-1])
    if len(parts) == 1 and not notes:
        assert state.voices == parts[0]
    assert state.voices_alert is alert
    expected = [message("engine_notes_heading"), *notes] if notes else []
    assert state.engine_notes.splitlines() == expected

