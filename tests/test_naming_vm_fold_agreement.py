import json

from naming_fakes import KEY, NamingRig, message, pick, same_as
from processing_fakes import PROMPT, FakeEngines, make_cfg


def test_the_list_the_dialog_confirmed_is_exactly_what_the_relabel_run_folds(tmp_path):
    from core.processing import Processor
    rig = NamingRig(tmp_path)
    original = json.loads(rig.voiceprints.read_text(encoding="utf-8"))
    vm = rig.vm()
    pick(vm, 0, "Ann")
    pick(vm, 1, "Zed")
    pick(vm, 3, same_as("Speaker 2"))
    vm.request_save()
    confirmed = vm.state().modal_text
    vm.answer_save(True)
    assert confirmed == message("naming_save_confirm", names="Ann, Zed")

    log = []
    prompt = tmp_path / "summary_prompt.md"
    prompt.write_text(PROMPT, encoding="utf-8")
    notes = tmp_path / "campaign_notes.md"
    notes.write_text("notes", encoding="utf-8")
    Processor(rig.session, make_cfg(), engines=FakeEngines(log), voiceprints_path=rig.voiceprints,
              prompt_path=prompt, notes_path=notes, environ={},
              on_notice=lambda kind, detail: log.append(("notice", kind, detail))).run(relabel=True)

    assert [e for e in log if e[0] == "notice"] == [("notice", "voiceprints_saved", ["Ann", "Zed"])]
    prints = json.loads(rig.voiceprints.read_text(encoding="utf-8"))
    assert prints["Ann"]["count"] == 2
    assert prints["Zed"]["count"] == 2
    assert prints["Zed"]["sources"] == [f"{KEY}/SPEAKER_00", f"{KEY}/SPEAKER_03"]
    assert prints["Dave"] == original["Dave"]
