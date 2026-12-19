import json
import string
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace

import pytest
from wizard_fakes import (SERVICE_USER, TOK, FakeFetcher, FakeHub, FakeInstaller, FakeStore,
                          settle)

import core.settings

ORDER = ["welcome", "data_folder", "hardware", "install", "hf_account", "model_terms",
         "create_token"]
PAGES8 = ORDER + ["verify_download"]
PAGES9 = PAGES8 + ["audio"]
PAGES10 = PAGES9 + ["campaign"]
PAGES8_NO_INSTALL = [page for page in PAGES10 if page != "install"]
SETTINGS_FILE = "settings.json"


def gtx():
    from core.hardware import GpuInfo
    return GpuInfo("NVIDIA GeForce GTX 1060 6GB", (6, 1), 6144)


class Immediate:
    def submit(self, fn):
        future = Future()
        try:
            future.set_result(fn())
        except BaseException as exc:
            future.set_exception(exc)
        return future


class Held:
    def __init__(self):
        self.queue = []

    def submit(self, fn):
        future = Future()
        self.queue.append((fn, future))
        return future

    def run(self):
        queue, self.queue = self.queue, []
        for fn, future in queue:
            try:
                future.set_result(fn())
            except BaseException as exc:
                future.set_exception(exc)


class Browser:
    def __init__(self):
        self.urls = []
        self.result = True
        self.error = None

    def __call__(self, url):
        self.urls.append(url)
        if self.error is not None:
            raise self.error
        return self.result


class Probes:
    def __init__(self, gpu, cores, ram):
        self.gpu, self.cores, self.ram = gpu, cores, ram
        self.gpu_calls = self.cores_calls = self.ram_calls = 0

    def probe_gpu(self):
        self.gpu_calls += 1
        if isinstance(self.gpu, BaseException):
            raise self.gpu
        return self.gpu

    def cpu_count(self):
        self.cores_calls += 1
        return self.cores

    def probe_ram_mb(self):
        self.ram_calls += 1
        return self.ram

    def total_calls(self):
        return self.gpu_calls + self.cores_calls + self.ram_calls


def services(token=None):
    store = FakeStore({SERVICE_USER: token} if token else None)
    return {"store": store, "hub": FakeHub(), "fetcher": FakeFetcher()}


def build(tmp_path, mode="all", step=None, *, executor=None, env=None, gpu="gtx", cores=6,
          ram=None, seed=None, settings_dir=None, default=None, store=None, hub=None, fetcher=None,
          installer=None):
    from app.wizard_vm import WizardDeps, WizardViewModel
    settings_dir = Path(settings_dir) if settings_dir is not None else tmp_path / "settings"
    if seed:
        core.settings.update_settings(settings_dir, **seed)
    default = Path(default) if default is not None else tmp_path / "Data"
    executor = executor if executor is not None else Immediate()
    browser = Browser()
    probes = Probes(gtx() if gpu == "gtx" else gpu, cores, ram)
    installer = installer if installer is not None else FakeInstaller()
    extras = {name: value for name, value in
              (("store", store), ("hub", hub), ("fetcher", fetcher)) if value is not None}
    deps = WizardDeps(open_url=browser, submit=executor.submit, env=dict(env or {}),
                      probe_gpu=probes.probe_gpu, cpu_count=probes.cpu_count,
                      probe_ram_mb=probes.probe_ram_mb, installer=installer, **extras)
    vm = WizardViewModel(settings_dir, default, deps, mode, step=step)
    return SimpleNamespace(vm=vm, browser=browser, probes=probes, executor=executor, store=store,
                           installer=installer, settings_dir=settings_dir, default=default)


def walk(vm, limit=12):
    seen = []
    state = vm.tick()
    for _ in range(limit):
        if state.finished:
            break
        seen.append(state)
        if state.step == "verify_download":
            vm.verify(TOK)
            settle(vm)
        if state.step == "campaign":
            vm.set_campaign_name("Test Campaign")
            vm.set_player(0, "Me", "Dungeon Master")
        install_if_needed(vm)
        vm.go_next()
        state = vm.tick()
    return seen, state


def install_if_needed(vm):
    state = vm.tick()
    if state.step == "install" and not state.next_enabled:
        vm.start_install()
        settle(vm)


def advance_to(vm, step):
    state = vm.tick()
    for _ in range(12):
        if state.step == step:
            return state
        install_if_needed(vm)
        vm.go_next()
        state = vm.tick()
    raise AssertionError(f"never reached {step}")


def done(settings_dir):
    return core.settings.load_settings(settings_dir)["wizard_done"]


def raw(settings_dir):
    path = Path(settings_dir) / SETTINGS_FILE
    return path.read_bytes() if path.exists() else None


def position(n, total):
    from app.messages import MESSAGES
    return MESSAGES["wizard_position"].format(n=n, total=total)


@pytest.mark.parametrize("content, token, expected", [
    pytest.param(None, None, True, id="a-no-settings-file"),
    pytest.param({"wizard_done": PAGES10}, TOK, False, id="b-ten-pages-done-and-a-token"),
    pytest.param({"wizard_done": PAGES10}, None, True, id="c-ten-pages-done-but-no-token"),
    pytest.param({"wizard_done": ORDER}, TOK, True, id="d-verify-download-not-done"),
    pytest.param({"wizard_done": PAGES10 + ["future"]}, TOK, False,
                 id="e-unknown-ids-ignored"),
    pytest.param({"wizard_done": PAGES10}, "store-raises", True, id="f-store-read-fails"),
    pytest.param("{", TOK, True, id="g-unreadable-file"),
    pytest.param({"wizard_done": ORDER + ["future"]}, TOK, True, id="h-unknown-id-does-not-fill-a-slot"),
    pytest.param({"wizard_done": ORDER[:-1] + ["verify_download", "campaign"]}, TOK, True,
                 id="i-campaign-done-does-not-fill-another-slot"),
    pytest.param({"wizard_done": PAGES8_NO_INSTALL}, TOK, True, id="j-install-page-not-done"),
    pytest.param({"wizard_done": PAGES8}, TOK, True, id="k-audio-page-not-done"),
    pytest.param({"wizard_done": PAGES9}, TOK, True, id="l-campaign-page-not-done"),
])
def test_needs_wizard_wants_the_ten_pages_done_and_a_stored_token(tmp_path, content, token, expected):
    from app.wizard_vm import needs_wizard
    if isinstance(content, dict):
        (tmp_path / SETTINGS_FILE).write_text(json.dumps(content), encoding="utf-8")
    elif content is not None:
        (tmp_path / SETTINGS_FILE).write_text(content, encoding="utf-8")
    store = FakeStore(fail={"get"}) if token == "store-raises" else services(token)["store"]
    assert needs_wizard(tmp_path, store) is expected


def test_data_root_for_uses_the_saved_absolute_path_and_otherwise_the_default(tmp_path):
    from app.wizard_vm import data_root_for
    default = tmp_path / "Default"
    assert data_root_for(tmp_path / "unset", default) == default

    relative = tmp_path / "relative"
    relative.mkdir()
    (relative / SETTINGS_FILE).write_text(json.dumps({"data_root": "rel/dir"}), encoding="utf-8")
    assert data_root_for(relative, default) == default

    saved = tmp_path / "saved"
    core.settings.update_settings(saved, data_root=str(tmp_path / "Mine"))
    assert data_root_for(saved, default) == Path(tmp_path / "Mine")


def test_a_first_run_walks_the_ten_pages_in_order_and_finishes(tmp_path):
    from app.wizard_vm import PAGES, needs_wizard
    assert list(PAGES) == PAGES10
    rig = build(tmp_path, "first_run", **services())
    seen, last = walk(rig.vm)
    assert [s.step for s in seen] == PAGES10
    assert len(rig.installer.calls) == 1
    assert seen[0].position == position(1, 10)
    assert [s.step for s in seen if s.next_label == "Finish"] == ["campaign"]
    assert {s.next_label for s in seen if s.step != "campaign"} == {"Next"}
    assert last.finished is True
    assert set(done(rig.settings_dir)) == set(PAGES10)
    assert needs_wizard(rig.settings_dir, rig.store) is False


@pytest.mark.parametrize("seed_done, token, expected_steps", [
    pytest.param(["welcome", "hardware"], None,
                 ["data_folder", "install", "hf_account", "model_terms", "create_token",
                  "verify_download", "audio", "campaign"], id="two-done"),
    pytest.param(ORDER, TOK, ["verify_download", "audio", "campaign"],
                 id="seven-done-with-a-token"),
    pytest.param(PAGES8_NO_INSTALL, TOK, ["install"],
                 id="the-nine-other-pages-done-with-a-token"),
    pytest.param(PAGES8, TOK, ["audio", "campaign"], id="the-eight-older-pages-done-with-a-token"),
    pytest.param(PAGES9, TOK, ["campaign"], id="the-nine-older-pages-done-with-a-token"),
    pytest.param(PAGES10, None, ["verify_download"], id="ten-done-with-an-empty-store"),
    pytest.param(PAGES10, TOK, [], id="ten-done-with-a-token"),
])
def test_first_run_shows_only_the_undone_pages(tmp_path, seed_done, token, expected_steps):
    rig = build(tmp_path, "first_run", seed={"wizard_done": seed_done}, **services(token))
    first = rig.vm.tick()
    if not expected_steps:
        assert first.finished is True
        assert first.step is None
        assert rig.probes.total_calls() == 0
        return
    assert first.position == position(1, len(expected_steps))
    seen, last = walk(rig.vm)
    assert [s.step for s in seen] == expected_steps
    assert last.finished is True


@pytest.mark.parametrize("mode, step, expected", [
    pytest.param("all", None, PAGES10, id="all-lists-the-ten"),
    pytest.param("one", "hf_account", ["hf_account"], id="one-single-page"),
    pytest.param("one", "install", ["install"], id="one-install"),
    pytest.param("one", "verify_download", ["verify_download"], id="one-verify-download"),
    pytest.param("one", "audio", ["audio"], id="one-audio"),
    pytest.param("one", "campaign", ["campaign"], id="one-campaign"),
])
def test_all_and_one_modes_show_the_requested_pages(tmp_path, mode, step, expected):
    wired = services() if "verify_download" in expected else {}
    rig = build(tmp_path, mode, step, seed={"wizard_done": PAGES10}, **wired)
    first = rig.vm.tick()
    if mode == "one":
        assert first.next_label == "Finish"
        assert first.back_enabled is False
    seen, last = walk(rig.vm)
    assert [s.step for s in seen] == expected
    assert last.finished is True


@pytest.mark.parametrize("mode, step", [
    pytest.param("one", "bogus", id="one-bogus"),
    pytest.param("x", None, id="unknown-mode"),
])
def test_one_mode_and_unknown_modes_reject_pages_that_do_not_exist(tmp_path, mode, step):
    with pytest.raises(ValueError):
        build(tmp_path, mode, step)


@pytest.mark.parametrize("page", ["welcome", "hf_account", "model_terms", "create_token"])
def test_next_marks_an_informational_page_done_and_back_never_unmarks(tmp_path, page):
    rig = build(tmp_path, "all")
    vm = rig.vm
    state = advance_to(vm, page)
    index = ORDER.index(page)
    if index == 0:
        assert state.back_enabled is False
        vm.go_back()
        assert vm.tick().step == "welcome"
        assert done(rig.settings_dir) == []
    else:
        assert state.back_enabled is True
        vm.go_back()
        previous = vm.tick()
        assert previous.step == ORDER[index - 1]
        assert ORDER[index - 1] in done(rig.settings_dir)
        install_if_needed(vm)
        vm.go_next()
        assert vm.tick().step == page
    before = set(done(rig.settings_dir))
    assert page not in before
    vm.go_next()
    after = vm.tick()
    assert set(done(rig.settings_dir)) == before | {page}
    assert after.step == PAGES8[index + 1]


def test_a_failed_progress_save_keeps_the_page_and_shows_the_notice(tmp_path):
    from app.messages import MESSAGES
    blocker = tmp_path / "settings_is_a_file"
    blocker.write_text("not a folder", encoding="utf-8")
    rig = build(tmp_path, "all", settings_dir=blocker)
    rig.vm.go_next()
    state = rig.vm.tick()
    assert state.step == "welcome"
    assert state.finished is False
    assert state.notice == MESSAGES["setup_save_failed"].format(path=blocker)


def test_finishing_a_single_page_run_sets_finished_and_a_further_next_writes_nothing(
        tmp_path, monkeypatch):
    rig = build(tmp_path, "one", "welcome")
    rig.vm.go_next()
    assert rig.vm.tick().finished is True
    assert done(rig.settings_dir) == ["welcome"]
    before = raw(rig.settings_dir)
    writes = []
    real = core.settings.atomic_write_json
    monkeypatch.setattr(core.settings, "atomic_write_json",
                        lambda path, data: (writes.append(path), real(path, data))[1])
    rig.vm.go_next()
    assert writes == []
    assert raw(rig.settings_dir) == before
    assert rig.vm.tick().finished is True


@pytest.mark.parametrize("page", PAGES8)
def test_each_page_offers_exactly_its_constant_links_and_open_link_opens_that_url(tmp_path, page):
    from app.messages import MESSAGES
    from core.hf_token import JOIN_URL, REPOS, TOKENS_URL, terms_url
    d, s = REPOS
    expected = {
        "hf_account": ((MESSAGES["link_join"], JOIN_URL),),
        "model_terms": ((MESSAGES["link_terms"].format(model=d), terms_url(d)),
                        (MESSAGES["link_terms"].format(model=s), terms_url(s))),
        "create_token": ((MESSAGES["link_tokens"], TOKENS_URL),),
        "verify_download": ((MESSAGES["link_tokens"], TOKENS_URL),
                            (MESSAGES["link_terms"].format(model=d), terms_url(d)),
                            (MESSAGES["link_terms"].format(model=s), terms_url(s))),
    }.get(page, ())
    rig = build(tmp_path, "all")
    state = advance_to(rig.vm, page)
    assert tuple(tuple(link) for link in state.links) == expected
    for i, (_label, url) in enumerate(state.links):
        rig.browser.urls.clear()
        rig.vm.open_link(i)
        assert rig.browser.urls == [url]
    assert rig.vm.tick().step == page


@pytest.mark.parametrize("failure", ["returns-false", "raises-oserror"])
def test_a_browser_failure_shows_the_link_notice_and_keeps_the_page(tmp_path, failure):
    from app.messages import MESSAGES
    from core.hf_token import JOIN_URL
    rig = build(tmp_path, "all")
    advance_to(rig.vm, "hf_account")
    if failure == "returns-false":
        rig.browser.result = False
    else:
        rig.browser.error = OSError("no browser")
    rig.vm.open_link(0)
    state = rig.vm.tick()
    assert state.notice == MESSAGES["link_failed"].format(url=JOIN_URL)
    assert state.step == "hf_account"


@pytest.mark.parametrize("index", [1, -1])
def test_open_link_rejects_an_index_outside_the_pages_links(tmp_path, index):
    rig = build(tmp_path, "all")
    advance_to(rig.vm, "hf_account")
    with pytest.raises(ValueError):
        rig.vm.open_link(index)
    assert rig.browser.urls == []


def test_the_folder_shows_the_default_then_the_saved_path_and_choose_folder_updates_it(tmp_path):
    rig = build(tmp_path, "one", "data_folder")
    assert rig.vm.tick().folder == str(rig.default)
    chosen = tmp_path / "X"
    rig.vm.choose_folder(str(chosen))
    assert rig.vm.tick().folder == str(chosen)
    rig.vm.choose_folder("")
    assert rig.vm.tick().folder == str(chosen)

    saved = tmp_path / "Saved"
    rig2 = build(tmp_path, "one", "data_folder", seed={"data_root": str(saved)},
                 settings_dir=tmp_path / "settings2")
    assert rig2.vm.tick().folder == str(saved)


def test_next_on_the_data_folder_page_creates_and_saves_the_chosen_folder(tmp_path):
    rig = build(tmp_path, "all", default=tmp_path / "Default")
    advance_to(rig.vm, "data_folder")
    chosen = tmp_path / "Data"
    rig.vm.choose_folder(str(chosen))
    rig.vm.go_next()
    state = rig.vm.tick()
    assert chosen.is_dir()
    assert not (tmp_path / "Default").exists()
    assert core.settings.load_settings(rig.settings_dir)["data_root"] == str(chosen)
    assert "data_folder" in done(rig.settings_dir)
    assert state.step == "hardware"


def test_a_onedrive_folder_waits_for_the_answer_and_writes_nothing_until_keep(tmp_path):
    from app.messages import MESSAGES
    cloud = tmp_path / "OneDrive"
    chosen = cloud / "DnD"
    rig = build(tmp_path, "all", env={"OneDrive": str(cloud)})
    advance_to(rig.vm, "data_folder")
    before = raw(rig.settings_dir)
    assert rig.vm.tick().back_enabled is True
    rig.vm.choose_folder(str(chosen))
    rig.vm.go_next()
    state = rig.vm.tick()
    assert state.modal == "onedrive"
    assert state.modal_text == MESSAGES["data_folder_onedrive"].format(path=chosen)
    assert state.step == "data_folder"
    assert (state.back_enabled, state.next_enabled) == (False, False)
    assert not chosen.exists()
    assert raw(rig.settings_dir) == before

    rig.vm.answer_onedrive(False)
    state = rig.vm.tick()
    assert state.modal is None
    assert not chosen.exists()
    assert raw(rig.settings_dir) == before

    rig.vm.go_next()
    assert rig.vm.tick().modal == "onedrive"
    rig.vm.answer_onedrive(True)
    state = rig.vm.tick()
    assert chosen.is_dir()
    assert core.settings.load_settings(rig.settings_dir)["data_root"] == str(chosen)
    assert state.modal is None
    assert state.step == "hardware"


def test_keep_anyway_saves_the_path_that_raised_the_warning_and_an_unprompted_answer_does_nothing(
        tmp_path):
    cloud = tmp_path / "OneDrive"
    a, b = cloud / "A", cloud / "B"
    rig = build(tmp_path, "all", env={"OneDrive": str(cloud)})
    advance_to(rig.vm, "data_folder")
    rig.vm.choose_folder(str(a))
    rig.vm.go_next()
    assert rig.vm.tick().modal == "onedrive"
    rig.vm.choose_folder(str(b))
    assert rig.vm.tick().folder == str(a)
    rig.vm.answer_onedrive(True)
    assert core.settings.load_settings(rig.settings_dir)["data_root"] == str(a)
    assert a.is_dir()
    assert not b.exists()

    other = build(tmp_path / "second", "all", env={"OneDrive": str(cloud)})
    advance_to(other.vm, "data_folder")
    other.vm.choose_folder(str(b))
    before = raw(other.settings_dir)
    other.vm.answer_onedrive(True)
    state = other.vm.tick()
    assert not b.exists()
    assert raw(other.settings_dir) == before
    assert (state.step, state.modal) == ("data_folder", None)


@pytest.mark.parametrize("via_onedrive", [False, True], ids=["plain-folder", "kept-onedrive-folder"])
def test_a_folder_that_cannot_be_created_shows_the_notice_and_does_not_advance(tmp_path, via_onedrive):
    from app.messages import MESSAGES
    env = {}
    if via_onedrive:
        cloud = tmp_path / "OneDrive"
        cloud.mkdir()
        env = {"OneDrive": str(cloud)}
        blocker = cloud / "blocker"
    else:
        blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a folder", encoding="utf-8")
    chosen = blocker / "DnD"
    rig = build(tmp_path, "all", env=env)
    advance_to(rig.vm, "data_folder")
    before = raw(rig.settings_dir)
    rig.vm.choose_folder(str(chosen))
    rig.vm.go_next()
    if via_onedrive:
        assert rig.vm.tick().modal == "onedrive"
        rig.vm.answer_onedrive(True)
    state = rig.vm.tick()
    assert state.notice == MESSAGES["data_folder_failed"].format(path=chosen)
    assert state.step == "data_folder"
    assert state.modal is None
    assert raw(rig.settings_dir) == before


def test_the_hardware_probe_runs_once_off_the_ui_thread_and_gates_next_until_it_finishes(tmp_path):
    from app.messages import MESSAGES
    held = Held()
    rig = build(tmp_path, "all", executor=held, cores=6, ram=16301)
    vm, probes = rig.vm, rig.probes
    assert held.queue == []
    assert vm.tick().step == "welcome"
    vm.go_next()
    assert vm.tick().step == "data_folder"
    assert probes.total_calls() == 0
    vm.go_next()
    state = vm.tick()
    assert state.step == "hardware"
    assert len(held.queue) == 1
    assert probes.total_calls() == 0
    assert state.busy is True
    assert state.hardware_lines == (MESSAGES["hw_checking"],)
    assert (state.back_enabled, state.next_enabled) == (False, False)
    vm.go_next()
    vm.go_back()
    assert vm.tick().step == "hardware"

    held.run()
    state = vm.tick()
    gpu_name = gtx().name
    assert state.hardware_lines == (
        MESSAGES["hw_gpu_fast"].format(gpu=gpu_name),
        MESSAGES["hw_summary"].format(cores=6, ram_gb=16),
        MESSAGES["hw_tier_live"].format(tier="balanced"),
        MESSAGES["hw_tier_final"].format(tier="the most accurate"))
    assert state.busy is False
    assert state.next_enabled is True
    lines = state.hardware_lines

    vm.go_back()
    assert vm.tick().step == "data_folder"
    vm.go_next()
    again = vm.tick()
    assert again.step == "hardware"
    assert held.queue == []
    assert again.hardware_lines == lines
    assert (probes.gpu_calls, probes.cores_calls, probes.ram_calls) == (1, 1, 1)


@pytest.mark.parametrize("case", ["a-saved-final-tier", "b-cpu-default", "c-cpu-live-on"])
def test_the_hardware_page_shows_the_tiers_from_the_settings_and_the_live_line_only_when_enabled(
        tmp_path, case):
    from app.messages import MESSAGES
    if case == "a-saved-final-tier":
        rig = build(tmp_path, "one", "hardware", cores=6, ram=16301, seed={"final_tier": "fastest"})
        expected = (MESSAGES["hw_gpu_fast"].format(gpu=gtx().name),
                    MESSAGES["hw_summary"].format(cores=6, ram_gb=16),
                    MESSAGES["hw_tier_live"].format(tier="balanced"),
                    MESSAGES["hw_tier_final"].format(tier="the fastest"))
    elif case == "b-cpu-default":
        rig = build(tmp_path, "one", "hardware", gpu=None, cores=8, ram=16384)
        expected = (MESSAGES["hw_cpu"],
                    MESSAGES["hw_summary"].format(cores=8, ram_gb=16),
                    MESSAGES["hw_tier_final"].format(tier="balanced"))
    else:
        rig = build(tmp_path, "one", "hardware", gpu=None, cores=8, ram=16384,
                    seed={"live_transcript": True})
        expected = (MESSAGES["hw_cpu"],
                    MESSAGES["hw_summary"].format(cores=8, ram_gb=16),
                    MESSAGES["hw_tier_live"].format(tier="the fastest"),
                    MESSAGES["hw_tier_final"].format(tier="balanced"))
    assert rig.vm.tick().hardware_lines == expected


@pytest.mark.parametrize("case", ["a-unknown-cores", "b-unknown-ram", "c-probe-raises"])
def test_unknown_hardware_facts_fall_back_cautiously_and_a_failed_probe_still_lets_next_work(
        tmp_path, case):
    from app.messages import MESSAGES
    if case == "a-unknown-cores":
        rig = build(tmp_path, "one", "hardware", gpu=None, cores=None, ram=16384)
        expected = (MESSAGES["hw_cpu"],
                    MESSAGES["hw_summary"].format(cores=1, ram_gb=16),
                    MESSAGES["hw_tier_final"].format(tier="the fastest"))
    elif case == "b-unknown-ram":
        rig = build(tmp_path, "one", "hardware", gpu=None, cores=8, ram=None)
        expected = (MESSAGES["hw_cpu"], MESSAGES["hw_tier_final"].format(tier="the fastest"))
    else:
        rig = build(tmp_path, "one", "hardware", gpu=RuntimeError("nvidia-smi exploded"))
        expected = (MESSAGES["hw_probe_failed"],)
    state = rig.vm.tick()
    assert state.hardware_lines == expected
    assert state.busy is False
    assert state.next_enabled is True


def test_next_on_the_hardware_page_marks_it_done_without_touching_the_saved_tiers(tmp_path):
    rig = build(tmp_path, "one", "hardware",
                seed={"live_tier": "most_accurate", "final_tier": None})
    assert rig.vm.tick().next_enabled is True
    rig.vm.go_next()
    assert rig.vm.tick().finished is True
    settings = core.settings.load_settings(rig.settings_dir)
    assert "hardware" in settings["wizard_done"]
    assert settings["live_tier"] == "most_accurate"
    assert settings["final_tier"] is None


def test_the_wizard_messages_format_with_exactly_their_placeholders_and_name_no_assistant():
    from app.messages import MESSAGES, TIER_NAMES, WIZARD_PAGES
    from core.hardware import TIERS
    placeholders = {"wizard_position": {"n", "total"}, "link_join": set(),
                    "link_terms": {"model"}, "link_tokens": set(), "link_failed": {"url"},
                    "hw_checking": set(), "hw_probe_failed": set(), "hw_tier_live": {"tier"},
                    "hw_tier_final": {"tier"}}
    texts = []
    for key, fields in placeholders.items():
        text = MESSAGES[key]
        found = {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}
        assert found == fields, key
        rendered = text.format(**{name: "x" for name in fields})
        assert "{" not in rendered and "}" not in rendered, key
        texts.append(text)
    for step in PAGES10:
        title, body = WIZARD_PAGES[step]
        assert title.strip() and body.strip(), step
        texts += [title, body]
    assert set(TIERS) <= set(TIER_NAMES)
    assert all(TIER_NAMES[tier].strip() for tier in TIERS)
    texts += [TIER_NAMES[tier] for tier in TIERS]
    assert not [t for t in texts if "claude" in t.casefold()]
