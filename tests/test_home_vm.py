import pytest
from encyclopedia_fakes import (GONE, ILSA_CLOAK, ILSA_SECRET, S5, bf_entities, bf_hooks, log_path, write_bf,
                                write_log)
from home_fakes import (HOME_BF, JF_ROWS, NO_CAMPAIGN, PARTY_ROWS, PARTY_UNREADABLE, STORY_EMPTY, STORY_ROWS,
                        TRIGGER_PREFIX, home_state, memory_unreadable, texts_of, write_home_bf, write_jf,
                        write_pf)
from memory_select_fakes import S1, break_memory, write_store
from processing_fakes import snapshot

from core.memory_store import LogEntry


def new_vm():
    from app.home_vm import HomeViewModel
    return HomeViewModel()


def loaded(campaign):
    vm = new_vm()
    vm.load(campaign)
    return vm


def note(text):
    return (text, "", "note")


def no_campaign_state():
    return home_state([], title="", message=NO_CAMPAIGN)


def case_a_new_view_model(tmp_path):
    return None, no_campaign_state(), False


def case_b_load_none(tmp_path):
    return None, no_campaign_state(), True


def case_c_no_file_and_no_memory(tmp_path):
    campaign = tmp_path / "data" / "Camp"
    campaign.mkdir(parents=True)
    return campaign, home_state([note(STORY_EMPTY)]), True


def case_d_party_table_with_no_rows(tmp_path):
    campaign = write_bf(tmp_path)
    write_pf(campaign, {})
    return campaign, home_state(STORY_ROWS), True


def case_e_only_the_final_table(tmp_path):
    campaign = write_bf(tmp_path)
    (campaign / "campaign.toml").write_text("[final]\nnum_table_speakers = 3\n", encoding="utf-8")
    return campaign, home_state(STORY_ROWS), True


def case_f_campaign_file_is_not_toml(tmp_path):
    campaign = write_bf(tmp_path)
    (campaign / "campaign.toml").write_text("[", encoding="utf-8")
    return campaign, home_state([note(PARTY_UNREADABLE), *STORY_ROWS]), True


def case_g_party_value_is_not_text(tmp_path):
    campaign = write_bf(tmp_path)
    (campaign / "campaign.toml").write_text('[party]\n"Ann" = 3\n', encoding="utf-8")
    return campaign, home_state([note(PARTY_UNREADABLE), *STORY_ROWS]), True


def case_h_an_entity_file_is_unreadable(tmp_path):
    campaign = write_home_bf(tmp_path)
    broken = break_memory(campaign)
    return campaign, home_state([*PARTY_ROWS, note(memory_unreadable(broken))]), True


def case_i_a_log_file_is_unreadable(tmp_path):
    campaign = write_store(tmp_path / "data" / "Camp", bf_entities(), bf_hooks())
    write_pf(campaign)
    broken = log_path(campaign, S1)
    broken.parent.mkdir(parents=True)
    broken.write_text(f'session = "{S1}"\ncolour = "red"\n', encoding="utf-8")
    return campaign, home_state([*PARTY_ROWS, note(memory_unreadable(broken))]), True


def case_j_party_and_a_hook_but_no_log(tmp_path):
    return write_jf(tmp_path), home_state(JF_ROWS), True


@pytest.mark.parametrize("build", [
    pytest.param(case_a_new_view_model, id="new-view-model-asks-for-a-campaign"),
    pytest.param(case_b_load_none, id="load-none-asks-for-a-campaign"),
    pytest.param(case_c_no_file_and_no_memory, id="no-campaign-file-and-no-memory-gives-only-the-hint"),
    pytest.param(case_d_party_table_with_no_rows, id="empty-party-table-has-no-party-heading"),
    pytest.param(case_e_only_the_final_table, id="missing-party-has-no-party-heading"),
    pytest.param(case_f_campaign_file_is_not_toml, id="unreadable-campaign-file-keeps-the-story"),
    pytest.param(case_g_party_value_is_not_text, id="party-value-of-the-wrong-type-keeps-the-story"),
    pytest.param(case_h_an_entity_file_is_unreadable, id="unreadable-entity-keeps-the-party"),
    pytest.param(case_i_a_log_file_is_unreadable, id="unreadable-log-names-the-log-file"),
    pytest.param(case_j_party_and_a_hook_but_no_log, id="no-log-gives-the-hint-after-the-party"),
])
def test_the_state_is_exactly_the_party_then_the_story_or_the_notice_for_each_unusable_source(tmp_path, build):
    campaign, expected, call_load = build(tmp_path)
    before = snapshot(tmp_path)
    vm = new_vm()
    if call_load:
        vm.load(campaign)
    assert vm.state() == expected
    assert snapshot(tmp_path) == before


def test_a_loaded_campaign_shows_its_name_the_party_in_file_order_and_the_briefing_without_its_triggers(tmp_path):
    campaign = write_home_bf(tmp_path)
    before = snapshot(tmp_path)
    vm = loaded(campaign)
    state = vm.state()
    assert state.message == ""
    assert state.title == "Camp"
    assert state.lines == tuple(texts_of(HOME_BF))
    assert state.line_alignments == tuple(row[1] for row in HOME_BF)
    assert state.line_kinds == tuple(row[2] for row in HOME_BF)
    assert state == home_state(HOME_BF)
    assert snapshot(tmp_path) == before


def test_load_rereads_both_sources_and_sync_reloads_only_when_the_campaign_differs_from_the_last_one_loaded(
        tmp_path):
    campaign = write_home_bf(tmp_path)
    other = write_home_bf(tmp_path, "Two")
    vm = loaded(campaign)
    before = vm.state()

    write_pf(campaign, {"Dee": "", "Eve": "Moss"})
    write_log(campaign, LogEntry(session=S5, saved_at="2026-12-30T09:00:00", in_world_date="",
                                 summary="Fled the city.", created=(), updated=(), facts=(), hooks=(),
                                 rejected=()))
    assert vm.sync(campaign) is False
    assert vm.state() == before
    assert "Eve plays Moss" not in before.lines

    vm.load(campaign)
    lines = list(vm.state().lines)
    assert lines[:3] == ["The party", "Dee, Dungeon Master", "Eve plays Moss"]
    assert "Fled the city." in lines
    sessions = [i for i, line in enumerate(lines) if line.startswith("2026-12-")]
    assert [lines[i].split(",")[0] for i in sessions] == [
        "2026-12-15_1900", "2026-12-22_1900", S5]
    assert not any(line.startswith("2026-12-08_1900") for line in lines)

    assert vm.sync(other) is True
    assert vm.state().title == "Two"
    assert vm.state() == home_state(HOME_BF, title="Two")
    assert vm.sync(None) is True
    assert vm.state() == no_campaign_state()
    assert vm.sync(None) is False
    assert new_vm().sync(campaign) is True


def test_no_row_of_any_kind_carries_a_fact_a_trigger_a_raw_id_a_line_break_or_a_double_space(tmp_path):
    state = loaded(write_home_bf(tmp_path)).state()
    assert len(state.lines) == len(HOME_BF)
    for text in state.lines:
        for forbidden in (ILSA_SECRET, ILSA_CLOAK, "When the moon is full", TRIGGER_PREFIX, GONE, "\n", "  "):
            assert forbidden not in text, text
