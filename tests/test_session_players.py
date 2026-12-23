import json

import pytest
from processing_fakes import LABELS, Rig, dump, make_cfg
from resplit_fakes import make_resplit_session, prepare_resplit, processed_rig, raw_diarization

FILE = "session_players.json"


def stored(session):
    return json.loads((session / FILE).read_text(encoding="utf-8"))


def holding(text):
    def apply(path):
        path.write_text(text, encoding="utf-8")
    return apply


def as_folder(path):
    path.mkdir()


@pytest.mark.parametrize("arrange, expected", [
    pytest.param(lambda path: None, None, id="missing"),
    pytest.param(as_folder, None, id="a-folder"),
    pytest.param(holding("{not json"), None, id="not-json"),
    pytest.param(holding("[4]"), None, id="a-list"),
    pytest.param(holding('{"players": "4"}'), None, id="text"),
    pytest.param(holding('{"players": true}'), None, id="a-boolean"),
    pytest.param(holding('{"players": 4.0}'), None, id="a-float"),
    pytest.param(holding('{"players": 0}'), None, id="zero"),
    pytest.param(holding('{"players": -1}'), None, id="negative"),
    pytest.param(holding('{"players": 20}'), None, id="twenty"),
    pytest.param(holding('{"people": 4}'), None, id="no-players-key"),
    pytest.param(holding('{"players": 1}'), 1, id="one"),
    pytest.param(holding('{"players": 19}'), 19, id="nineteen"),
])
def test_the_saved_number_is_read_only_when_it_is_a_whole_number_from_1_to_19(tmp_path, arrange, expected):
    from core.session_players import read_session_players
    arrange(tmp_path / FILE)

    assert read_session_players(tmp_path) == expected


@pytest.mark.parametrize("refused", [0, 20, True, "4"], ids=["zero", "twenty", "a-boolean", "text"])
def test_saving_an_unusable_number_is_refused_and_keeps_the_saved_one(tmp_path, refused):
    from core.session_players import save_session_players
    save_session_players(tmp_path, 5)

    with pytest.raises(ValueError):
        save_session_players(tmp_path, refused)

    assert stored(tmp_path) == {"players": 5}


def session_rig(tmp_path, *, source, campaign, content):
    rig = Rig(tmp_path, cfg=make_cfg(num_table_speakers=campaign))
    if source:
        manifest = rig.read_json("manifest.json")
        dump(rig.session_dir / "manifest.json", {**manifest, "source": source})
    if content is not None:
        (rig.session_dir / FILE).write_text(content, encoding="utf-8")
    rig.seed(diar=False)
    return rig


@pytest.mark.parametrize("source, campaign, content, low, high, origin, players", [
    pytest.param(None, 3, '{"players": 5}', 5, 6, "session", 5, id="live-saved"),
    pytest.param("import", 3, '{"players": 5}', 6, 7, "session", 5, id="import-saved"),
    pytest.param(None, 0, '{"players": 2}', 2, 3, "session", 2, id="live-saved-no-campaign-number"),
    pytest.param(None, 3, None, 3, 4, "campaign", 3, id="live-none-saved"),
    pytest.param("import", 3, None, 4, 5, "campaign", 3, id="import-none-saved"),
    pytest.param("import", 0, None, 0, 0, "campaign", 0, id="import-no-number-at-all"),
    pytest.param(None, 3, "{not json", 3, 4, "campaign", 3, id="live-damaged-file"),
])
def test_a_fresh_speaker_stage_looks_for_the_sessions_players_and_records_where_the_number_came_from(
        tmp_path, source, campaign, content, low, high, origin, players):
    rig = session_rig(tmp_path, source=source, campaign=campaign, content=content)

    rig.run()

    assert [(c["min_speakers"], c["max_speakers"]) for c in rig.engines.diarize_calls] == [(low, high)]
    assert rig.read_json("work/diarization.json")["requested"] == {
        "min": low, "max": high, "source": origin, "players": players}


def test_a_redo_uses_the_saved_number_and_leaves_its_file_byte_for_byte(tmp_path):
    rig = processed_rig(tmp_path, count=3)
    original = b'{ "players":5 }'
    (rig.session_dir / FILE).write_bytes(original)

    rig.run(redo=True)

    assert [(c["min_speakers"], c["max_speakers"]) for c in rig.engines.diarize_calls] == [(5, 6)]
    assert (rig.session_dir / FILE).read_bytes() == original


@pytest.mark.parametrize("saved, players", [pytest.param(5, 5, id="saved"), pytest.param(None, 3, id="none-saved")])
def test_a_resplit_looks_for_the_typed_count_and_records_the_players_without_saving_the_count(
        tmp_path, saved, players):
    rig = processed_rig(tmp_path, count=3, source="import")
    if saved is not None:
        dump(rig.session_dir / FILE, {"players": saved})
    proc = prepare_resplit(rig)

    proc.run(resplit=4)

    assert [(c["min_speakers"], c["max_speakers"]) for c in rig.engines.diarize_calls] == [(4, 5)]
    assert rig.read_json("work/diarization.json")["requested"] == {
        "min": 4, "max": 5, "source": "resplit", "players": players}
    if saved is None:
        assert not (rig.session_dir / FILE).exists()
    else:
        assert stored(rig.session_dir) == {"players": saved}


@pytest.mark.parametrize("extra, players", [
    pytest.param({"players": 5}, 5, id="known"),
    pytest.param({}, None, id="missing"),
    pytest.param({"players": True}, None, id="a-boolean"),
    pytest.param({"players": -1}, None, id="negative"),
    pytest.param({"players": "4"}, None, id="text"),
])
def test_an_unusable_players_value_in_a_run_record_drops_only_that_field(tmp_path, extra, players):
    from core.speaker_count import Requested, read_speaker_run
    record = {"min": 5, "max": 6, "source": "session", **extra}
    session = raw_diarization(tmp_path, {"turns": [], "labels": list(LABELS), "requested": record})

    assert read_speaker_run(session).requested == Requested(5, 6, "session", players)


def run_record(low, high, players=None, source="campaign"):
    record = {"min": low, "max": high, "source": source}
    return record if players is None else {**record, "players": players}


def delete_recording(session):
    dump(session / "manifest.json", {"session_start_epoch": 1000, "ended": True,
                                     "chunks": {"mic": [], "table": []}, "raw_audio": "deleted"})


@pytest.mark.parametrize("kwargs, saved, campaign, deleted, expected", [
    pytest.param({"requested": run_record(4, 5, 4)}, 5, None, False, 5, id="live-changed"),
    pytest.param({"requested": run_record(5, 6, 4), "source": "import"}, 5, None, False, 6,
                 id="import-changed"),
    pytest.param({"requested": run_record(5, 6, 5)}, 5, None, False, None, id="already-in-effect"),
    pytest.param({"requested": run_record(7, 8, 5, "resplit")}, 5, None, False, None,
                 id="a-resplit-count-does-not-count"),
    pytest.param({"requested": run_record(4, 5)}, 5, None, False, 5, id="old-record-differs"),
    pytest.param({"requested": run_record(5, 6)}, 5, None, False, None, id="old-record-same"),
    pytest.param({}, 5, None, False, 5, id="no-record"),
    pytest.param({"requested": run_record(4, 5, 4)}, None, 5, False, None, id="only-the-campaign-changed"),
    pytest.param({"requested": run_record(4, 5, 4)}, 5, None, True, None, id="recording-deleted"),
    pytest.param({"diarization": "missing"}, 5, None, False, None, id="no-speaker-run"),
    pytest.param({"requested": run_record(4, 5, 4), "manifest": "bad"}, 5, None, False, None,
                 id="unreadable-manifest"),
])
def test_a_headcount_is_pending_only_when_the_saved_number_was_not_in_effect_for_the_last_run(
        tmp_path, kwargs, saved, campaign, deleted, expected):
    from core.session_players import unused_headcount
    session = make_resplit_session(tmp_path, **kwargs)
    if saved is not None:
        dump(session / FILE, {"players": saved})
    if campaign is not None:
        (session.parent.parent / "campaign.toml").write_text(
            f'[party]\n"Zed" = "Z"\n[final]\nnum_table_speakers = {campaign}\n', encoding="utf-8")
    if deleted:
        delete_recording(session)

    assert unused_headcount(session) == expected
