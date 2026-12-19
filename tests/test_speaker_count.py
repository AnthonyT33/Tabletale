import pytest
from resplit_fakes import raw_diarization

LONG = "cluster " + "x" * 292


@pytest.mark.parametrize("messages, expected", [
    pytest.param(["Found only 4 clusters..."], ["Found only 4 clusters..."],
                 id="a-a-cluster-note-without-the-word-speaker-is-kept"),
    pytest.param(["The detected number of speakers (2) is outside..."],
                 ["The detected number of speakers (2) is outside..."],
                 id="b-a-speaker-note-without-the-word-cluster-is-kept"),
    pytest.param(["Too few CLUSTERS"], ["Too few CLUSTERS"], id="c-the-match-ignores-case"),
    pytest.param(["std(): degrees of freedom is <= 0", "Too few speakers"], ["Too few speakers"],
                 id="d-a-note-about-neither-is-dropped"),
    pytest.param(["Too few speakers\n   found"], ["Too few speakers found"],
                 id="e-line-breaks-and-runs-of-spaces-fold-to-one-space"),
    pytest.param([LONG], [LONG], id="f-a-300-character-note-is-kept-as-it-is"),
    pytest.param([LONG + "x"], [LONG + "\u2026"], id="g-a-301-character-note-is-cut-to-300-plus-an-ellipsis"),
    pytest.param(["cluster A", "cluster B", "cluster   A"], ["cluster A", "cluster B"],
                 id="h-of-two-notes-that-fold-to-the-same-text-the-first-stays-in-place"),
    pytest.param([f"cluster {i}" for i in range(1, 7)], [f"cluster {i}" for i in range(1, 6)],
                 id="i-only-the-first-five-distinct-notes-are-kept"),
])
def test_relevant_notes_keeps_notes_about_speakers_or_clusters_folded_cut_deduplicated_and_capped(
        messages, expected):
    from core.speaker_count import relevant_notes
    assert list(relevant_notes(messages)) == expected


def requested(low, high, source="campaign"):
    return {"min": low, "max": high, "source": source}


def run_of(labels, **extra):
    return {"turns": [], "labels": labels, **extra}


@pytest.mark.parametrize("content, found, has_requested, notes", [
    pytest.param(run_of(["A", "B", "C"]), 3, False, (), id="a-an-old-file-has-no-record-and-no-notes"),
    pytest.param(run_of(["A", "B"], requested=requested(True, 4)), 2, False, (), id="b-a-boolean-minimum"),
    pytest.param(run_of(["A", "B"], requested=requested(-1, 4)), 2, False, (), id="c-a-negative-minimum"),
    pytest.param(run_of(["A", "B"], requested=requested(5, 4)), 2, False, (), id="d-a-minimum-above-the-maximum"),
    pytest.param(run_of(["A", "B"], requested=requested(4.0, 5)), 2, False, (), id="e-a-float-minimum"),
    pytest.param(run_of(["A", "B"], requested=requested(4, 5, "typed")), 2, False, (),
                 id="f-an-unknown-source"),
    pytest.param(run_of(["A", "B"], engine_notes="x"), 2, False, (), id="g-notes-that-are-not-a-list"),
    pytest.param(run_of(["A", "B"], engine_notes=[1, "Found only 2 clusters"]), 2, False,
                 ("Found only 2 clusters",), id="h-a-list-keeps-only-its-strings"),
    pytest.param(run_of(["A", "B"], requested=requested(4, 5, "resplit"),
                        engine_notes=["Found only 2 clusters"]), 2, True, ("Found only 2 clusters",),
                 id="i-a-well-formed-record-is-kept"),
    pytest.param(run_of(["A", "B", "C"], requested=requested(0, 0)), 3, True, (),
                 id="j-no-count-set-is-a-record-too"),
    pytest.param(run_of(["A", "B"], engine_notes=[LONG + "x" * 4700]), 2, False, (LONG + "\u2026",),
                 id="m-a-5000-character-stored-note-is-cut-to-300-plus-an-ellipsis"),
    pytest.param(run_of(["A", "B"], engine_notes=["std(): degrees of freedom is <= 0"]), 2, False, (),
                 id="n-a-stored-note-about-neither-speakers-nor-clusters-is-dropped"),
    pytest.param(run_of(["A", "B"], engine_notes=[f"cluster {i}" for i in range(1, 8)]), 2, False,
                 tuple(f"cluster {i}" for i in range(1, 6)), id="o-seven-stored-notes-give-the-first-five"),
    pytest.param(None, None, False, (), id="k-a-missing-file-has-no-found-count"),
    pytest.param("{not json", None, False, (), id="l-a-file-that-is-not-json-has-no-found-count"),
])
def test_read_speaker_run_never_raises_reads_the_found_count_the_record_and_the_notes_and_drops_malformed_values(
        tmp_path, content, found, has_requested, notes):
    from core.speaker_count import read_speaker_run
    run = read_speaker_run(raw_diarization(tmp_path, content))
    assert run.found == found
    assert (run.requested is not None) is has_requested
    assert run.notes == notes

