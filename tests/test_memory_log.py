import pytest
from encyclopedia_fakes import ef_log, log_path, log_text, write_ef, write_log
from memory_fakes import assert_memory_error
from memory_select_fakes import S1, S2, break_memory
from processing_fakes import snapshot


def minimal_entry(session):
    from core.memory_store import LogEntry
    return LogEntry(session=session, saved_at="", in_world_date="", summary="", created=(),
                    updated=(), facts=(), hooks=(), rejected=())


def put_raw(campaign, name, content):
    path = campaign / "memory" / "log" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def case_fixture_campaign(tmp_path):
    return write_ef(tmp_path), ef_log()


def case_no_memory_folder(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    campaign.mkdir(parents=True)
    return campaign, ()


def case_memory_without_log_folder(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    (campaign / "memory" / "entities").mkdir(parents=True)
    return campaign, ()


def case_log_is_a_regular_file(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    (campaign / "memory").mkdir(parents=True)
    (campaign / "memory" / "log").write_text("not a folder", encoding="utf-8")
    return campaign, ()


def case_bom_prefixed_file(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    entry = ef_log()[0]
    put_raw(campaign, f"{S1}.toml", b"\xef\xbb\xbf" + log_text(entry).encode("utf-8"))
    return campaign, (entry,)


def case_file_holding_only_its_session(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    put_raw(campaign, f"{S2}.toml", f'session = "{S2}"\n')
    return campaign, (minimal_entry(S2),)


def case_stray_files_and_folders_are_ignored(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    entry = ef_log()[0]
    write_log(campaign, entry)
    put_raw(campaign, f"{S2}.toml.tmp", log_text(ef_log()[1]))
    put_raw(campaign, "notes.txt", "[")
    (campaign / "memory" / "log" / "y.toml").mkdir()
    return campaign, (entry,)


@pytest.mark.parametrize("make_case", [
    pytest.param(case_fixture_campaign, id="two-sessions-oldest-first-with-rejected-triple"),
    pytest.param(case_no_memory_folder, id="no-memory-folder"),
    pytest.param(case_memory_without_log_folder, id="memory-without-log-folder"),
    pytest.param(case_log_is_a_regular_file, id="log-is-a-regular-file"),
    pytest.param(case_bom_prefixed_file, id="bom-prefixed-file"),
    pytest.param(case_file_holding_only_its_session, id="only-the-session-key-gives-defaults"),
    pytest.param(case_stray_files_and_folders_are_ignored, id="stray-files-and-folders-ignored"),
])
def test_load_log_reads_the_log_entries_oldest_session_first_and_writes_nothing(tmp_path, make_case):
    from core.memory_store import load_log
    campaign, expected = make_case(tmp_path)
    before = snapshot(tmp_path)
    assert load_log(campaign) == expected
    assert snapshot(tmp_path) == before


def bad(content):
    return lambda campaign: put_raw(campaign, f"{S1}.toml", content)


BAD_LOGS = [
    pytest.param(bad("["), id="not-toml"),
    pytest.param(bad(b"\xff"), id="not-utf-8"),
    pytest.param(bad(f'session = "{S2}"\n'), id="session-differs-from-file-name"),
    pytest.param(bad('saved_at = "x"\n'), id="no-session"),
    pytest.param(bad(f'session = "{S1}"\ncolour = "red"\n'), id="unknown-key"),
    pytest.param(bad(f'session = "{S1}"\ncreated = "x"\n'), id="created-is-a-string"),
    pytest.param(bad(f'session = "{S1}"\nfacts = [1]\n'), id="facts-holds-a-number"),
    pytest.param(bad(f'session = "{S1}"\nsaved_at = 3\n'), id="saved-at-is-a-number"),
    pytest.param(bad(f'session = "{S1}"\n\n[[rejected]]\nsection = "a"\nreason = "b"\nrecord = "c"\n'
                     'extra = "d"\n'), id="rejected-with-an-extra-key"),
    pytest.param(bad(f'session = "{S1}"\n\n[[rejected]]\nsection = "a"\nreason = "b"\nrecord = 1\n'),
                 id="rejected-record-is-a-number"),
]


@pytest.mark.parametrize("make_bad", BAD_LOGS)
def test_an_unusable_log_file_refuses_the_log_load_naming_that_file_and_leaves_the_store_loadable(
        tmp_path, make_bad):
    from core.memory_store import load_log, load_store
    campaign = tmp_path / "data" / "Camp"
    path = make_bad(campaign)
    assert path == log_path(campaign, S1)
    with pytest.raises(ValueError) as caught:
        load_log(campaign)
    assert_memory_error(caught, "memory_file_unusable", path)
    assert S1 in load_store(campaign).saved_sessions


def test_a_broken_entity_file_does_not_stop_the_log_from_loading(tmp_path):
    from core.memory_store import load_log
    campaign = write_ef(tmp_path)
    break_memory(campaign)
    assert load_log(campaign) == ef_log()
