"""The setup window's faces and controls, driven through a scripted job. Needs a display; skipped without one."""
import importlib
import re
import shutil
import time

import pytest
from setup_fakes import FakeJob, make_state
from test_bootstrap import REPO

tkinter = pytest.importorskip("tkinter")
try:
    tkinter.Tk().destroy()
except tkinter.TclError:
    pytest.skip("Tk has no display", allow_module_level=True)
from tkinter import font as tkfont  # noqa: E402
from tkinter import ttk  # noqa: E402

LOG_PATH = r"C:\Users\Someone\AppData\Local\Programs\Tabletale\setup-log.txt"
REPO_ICON = REPO / "app" / "assets" / "icon" / "tabletale.ico"


@pytest.fixture
def sj():
    return importlib.import_module("core.setup_job")


@pytest.fixture
def sw():
    return importlib.import_module("core.setup_window")


@pytest.fixture
def root():
    window = tkinter.Tk()
    yield window
    try:
        window.destroy()
    except tkinter.TclError:
        pass


class SpyTk:
    """Every Tk root the code under test creates, and a hook run each time a root is mapped."""

    def __init__(self):
        self.roots = []
        self.on_map = None


@pytest.fixture
def spy_tk(monkeypatch):
    spy = SpyTk()

    class Spied(tkinter.Tk):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            spy.roots.append(self)
            self.bind("<Map>", lambda event: spy.on_map and str(event.widget) == "." and spy.on_map(self))

    monkeypatch.setattr(tkinter, "Tk", Spied)
    yield spy
    for window in spy.roots:
        if alive(window):
            window.destroy()


class Confirm:
    def __init__(self, answer=False, during=None):
        self.answer = answer
        self.during = during
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.during:
            self.during()
        return self.answer


def alive(root):
    try:
        return bool(root.winfo_exists())
    except tkinter.TclError:
        return False


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def pump(root, seconds=0.0, view=None, until=None):
    end = time.monotonic() + seconds
    next_poll = 0.0
    while True:
        if until and until():
            return True
        if not alive(root):
            return bool(until and until())
        root.update()
        if view and time.monotonic() >= next_poll:
            view.poll()
            next_poll = time.monotonic() + 0.1
        if time.monotonic() >= end:
            return bool(until and until())
        time.sleep(0.01)


def shown(root):
    root.update()
    return [w for w in walk(root) if w.winfo_ismapped()]


def text_of(widget):
    if widget.winfo_class() == "Text":
        return widget.get("1.0", "end")
    try:
        return str(widget.cget("text"))
    except tkinter.TclError:
        return ""


def visible_texts(root):
    return [text_of(w) for w in shown(root)]


def find_button(root, text, only_shown=False):
    widgets = shown(root) if only_shown else list(walk(root))
    found = [w for w in widgets if w.winfo_class() in ("TButton", "Button") and text_of(w) == text]
    return found[0] if found else None


def is_disabled(button):
    return bool(button.instate(["disabled"]))


def bar_of(root):
    bars = [w for w in walk(root) if w.winfo_class() == "TProgressbar"]
    assert len(bars) == 1
    return bars[0]


def bar_values(root, bar):
    values = []
    for _ in range(12):
        pump(root, 0.03)
        values.append(float(bar.cget("value")))
    return values


def shown_texts(root):
    return {w for w in shown(root) if w.winfo_class() == "Text"}


def open_details(root):
    before = shown_texts(root)
    find_button(root, importlib.import_module("core.setup_job").TEXT["details_show"]).invoke()
    after = shown_texts(root)
    assert len(after - before) == 1
    return next(iter(after - before))


def contents(text):
    return text.get("1.0", "end-1c").strip("\n").split("\n")


def build(sw, root, job, confirm=None):
    view = sw.SetupWindow(root, job, confirm or Confirm())
    view.poll()
    root.update()
    return view


@pytest.mark.parametrize("with_icon", [True, False], ids=["icon_present", "icon_missing"])
def test_the_window_opens_titled_fixed_in_size_and_centred_with_or_without_the_icon(
        sw, sj, tmp_path, with_icon):
    bs = importlib.import_module("core.bootstrap")
    lay = bs.layout(tmp_path)
    if with_icon:
        lay.icon.parent.mkdir(parents=True)
        shutil.copy(REPO_ICON, lay.icon)
    seen = {}

    class Probe(FakeJob):
        def start(self):
            root = tkinter._default_root
            root.update()
            seen.update(title=root.title(), resizable=tuple(bool(v) for v in root.resizable()),
                        geometry=root.geometry(), screen=(root.winfo_screenwidth(),
                                                          root.winfo_screenheight()))
            root.after(50, lambda: setattr(job, "current", make_state("cancelled")))
            super().start()

    job = Probe(make_state())

    code = sw.open_setup_window(lay, "first", lambda *args, **kwargs: job)

    width, height, x, y = map(int, re.fullmatch(r"(\d+)x(\d+)([+-]\d+)([+-]\d+)",
                                                seen["geometry"]).groups())
    assert seen["title"] == "Tabletale"
    assert seen["resizable"] == (False, False)
    assert (x, y) == sw.centre(*seen["screen"], width, height)
    assert job.start_calls == 1
    assert code == 1


def failed_state(**over):
    sj = importlib.import_module("core.setup_job")
    fields = dict(message=sj.TEXT["failed_offline"], log_path=LOG_PATH)
    fields.update(over)
    return make_state("failed", **fields)


def labels_in(root, sj):
    text = sj.TEXT
    return dict(
        retry=find_button(root, text["button_retry"], only_shown=True),
        close=find_button(root, text["button_close"], only_shown=True),
        cancel=find_button(root, text["button_cancel"], only_shown=True),
        texts=visible_texts(root))


@pytest.mark.parametrize("phase", ["running", "stopping"])
def test_a_working_face_shows_the_status_a_moving_bar_and_a_cancel_that_stops_being_pressable(
        sw, sj, root, phase):
    state = make_state() if phase == "running" else make_state("stopping", status=sj.TEXT["stopping"])
    build(sw, root, FakeJob(state))

    shown_now = labels_in(root, sj)

    assert any(state.status in t for t in shown_now["texts"])
    assert shown_now["retry"] is None and shown_now["close"] is None
    assert shown_now["cancel"] is not None
    assert is_disabled(shown_now["cancel"]) is (phase == "stopping")
    bar = bar_of(root)
    assert str(bar.cget("mode")) == "indeterminate"
    assert len(set(bar_values(root, bar))) > 3
    if phase == "running":
        assert any(state.step_label in t for t in shown_now["texts"])


@pytest.mark.parametrize("log_path", [LOG_PATH, None], ids=["with_log_path", "without_log_path"])
def test_the_failed_face_shows_the_message_the_log_path_when_there_is_one_and_two_buttons(
        sw, sj, root, log_path):
    state = failed_state(log_path=log_path)
    build(sw, root, FakeJob(state))

    shown_now = labels_in(root, sj)

    assert any(state.message in t for t in shown_now["texts"])
    saved = sj.TEXT["log_saved"].format(path=LOG_PATH)
    assert any(saved in t for t in shown_now["texts"]) is (log_path is not None)
    if log_path is None:
        assert not any(sj.TEXT["log_saved"].split("{")[0] in t for t in shown_now["texts"])
    assert shown_now["retry"] is not None and shown_now["close"] is not None
    assert shown_now["cancel"] is None


def test_a_run_that_fails_stops_the_bar_that_was_moving(sw, root):
    job = FakeJob(make_state())
    view = build(sw, root, job)
    bar = bar_of(root)
    assert len(set(bar_values(root, bar))) > 3

    job.push(failed_state())
    view.poll()
    root.update()

    assert len(set(bar_values(root, bar))) == 1


def managed(widget, root):
    while widget is not root:
        if not widget.winfo_manager():
            return False
        widget = widget.master
    return True


def managed_texts(root):
    return [text_of(w) for w in walk(root) if w is not root and managed(w, root)]


def managed_button(root, label):
    return any(w.winfo_class() in ("TButton", "Button") and text_of(w) == label and managed(w, root)
               for w in walk(root) if w is not root)


def look(root, sj):
    root.update_idletasks()
    width, height, x, y = map(int, re.fullmatch(r"(\d+)x(\d+)([+-]\d+)([+-]\d+)",
                                                root.geometry()).groups())
    return dict(size=(width, height), position=(x, y),
                screen=(root.winfo_screenwidth(), root.winfo_screenheight()),
                status=any(make_state().status in t for t in managed_texts(root)),
                cancel=managed_button(root, sj.TEXT["button_cancel"]),
                retry=managed_button(root, sj.TEXT["button_retry"]))


def test_the_window_is_first_mapped_on_the_jobs_real_first_state_already_centred_at_its_final_size(
        sw, sj, spy_tk, tmp_path):
    lay = importlib.import_module("core.bootstrap").layout(tmp_path)
    mapped, settled = [], []
    spy_tk.on_map = lambda root: mapped.append(look(root, sj))

    class Probe(FakeJob):
        def start(self):
            root = spy_tk.roots[0]
            root.after(250, lambda: settled.append(look(root, sj)))
            root.after(400, lambda: setattr(self, "current", make_state("cancelled")))
            super().start()

    code = sw.open_setup_window(lay, "first", lambda *args, **kwargs: Probe(make_state()))

    assert code == 1
    assert mapped and settled
    final = settled[0]
    assert final["position"] == sw.centre(*final["screen"], *final["size"])
    for first_sight in mapped:
        assert (first_sight["status"], first_sight["cancel"], first_sight["retry"]) == (True, True, False)
        assert (first_sight["size"], first_sight["position"]) == (final["size"], final["position"])


@pytest.mark.parametrize("target", ["theme_use", "layout", "families"])
def test_a_tk_error_while_building_the_view_is_reported_as_unavailable_and_leaves_no_window(
        sw, spy_tk, monkeypatch, tmp_path, target):
    bs = importlib.import_module("core.bootstrap")

    def broken(*args, **kwargs):
        raise tkinter.TclError("broken tcl install")

    owner = tkfont if target == "families" else ttk.Style
    monkeypatch.setattr(owner, target, broken)
    job = FakeJob()

    with pytest.raises(bs.SetupWindowUnavailable):
        sw.open_setup_window(bs.layout(tmp_path), "first", lambda *args, **kwargs: job)

    assert spy_tk.roots
    assert not any(alive(window) for window in spy_tk.roots)
    assert job.start_calls == 0


def test_the_details_panel_starts_hidden_toggles_read_only_and_keeps_the_newest_lines(sw, sj, root):
    text = sj.TEXT
    job = FakeJob()
    view = build(sw, root, job)
    first = [sj.TEXT["step_count"].format(n=1) + ": " + text["step_prepare"], "alpha", "beta"]
    job.push(make_state(), *first)
    view.poll()

    box = open_details(root)

    assert str(box.cget("state")) == "disabled"
    assert contents(box) == first
    assert find_button(root, text["details_hide"]) is not None
    assert find_button(root, text["details_show"]) is None
    lines = [f"line-{i:03d}" for i in range(600)]
    job.push(make_state(), *lines[:300])
    job.push(make_state(), *lines[300:])
    view.poll()
    view.poll()
    root.update()
    assert contents(box) == lines[-500:]
    find_button(root, text["details_hide"]).invoke()
    assert box not in shown_texts(root)
    assert find_button(root, text["details_show"]) is not None


@pytest.mark.parametrize("scrolled_up", [False, True], ids=["follows_from_the_bottom", "stays_when_scrolled_up"])
def test_new_output_scrolls_the_details_only_when_the_reader_was_at_the_bottom(sw, sj, root, scrolled_up):
    job = FakeJob()
    view = build(sw, root, job)
    box = open_details(root)
    job.push(make_state(), *[f"first-{i}" for i in range(200)])
    view.poll()
    root.update()
    box.yview_moveto(0 if scrolled_up else 1)
    root.update()

    job.push(make_state(), *[f"more-{i}" for i in range(50)])
    view.poll()
    root.update()

    if scrolled_up:
        assert box.yview()[0] == 0.0
    else:
        assert box.yview()[1] >= 0.999


def escape(root):
    root.focus_force()
    root.update()
    try:
        target = root.focus_get() or root
    except KeyError:
        target = root
    target.event_generate("<Escape>")
    root.update()


def close_box(root):
    root.tk.eval(root.protocol("WM_DELETE_WINDOW"))
    root.update()


def press_cancel(root):
    find_button(root, importlib.import_module("core.setup_job").TEXT["button_cancel"]).invoke()


STOP_CASES = [
    pytest.param(press_cancel, False, "running", 1, 0, True, id="a_cancel_button_answered_no"),
    pytest.param(press_cancel, True, "running", 1, 1, True, id="b_cancel_button_answered_yes"),
    pytest.param(close_box, True, "running", 1, 1, True, id="c_close_box_answered_yes"),
    pytest.param(escape, False, "running", 1, 0, True, id="c_escape_answered_no"),
    pytest.param(close_box, True, "failed", 0, 0, False, id="d_close_box_on_failed_just_closes"),
    pytest.param(close_box, True, "stopping", 0, 0, True, id="e_close_box_while_stopping_is_ignored"),
]


@pytest.mark.parametrize("act, answer, phase, asked, cancelled, stays_open", STOP_CASES)
def test_stopping_asks_first_and_only_a_yes_cancels_while_a_failed_window_just_closes(
        sw, root, act, answer, phase, asked, cancelled, stays_open):
    state = {"running": make_state(), "stopping": make_state("stopping"), "failed": failed_state()}[phase]
    job, confirm = FakeJob(state), Confirm(answer)
    view = build(sw, root, job, confirm)

    act(root)

    assert confirm.calls == asked
    assert job.cancel_calls == cancelled
    assert alive(root) is stays_open
    if not stays_open:
        assert view.result == 1


def test_a_job_that_finishes_while_the_stop_question_is_open_is_followed_after_the_answer(sw, root):
    job = FakeJob()
    job.cancel_result = False
    inside = []
    view = None

    def meanwhile():
        job.push(make_state("done", status="all done"))
        view.poll()
        pump(root, sw.DONE_HOLD_MS / 1000 + 0.4, view=view)
        inside.append(alive(root))

    confirm = Confirm(True, meanwhile)
    view = build(sw, root, job, confirm)

    press_cancel(root)

    assert inside == [True]
    assert job.cancel_calls == 1
    assert pump(root, 3, view=view, until=lambda: not alive(root))
    assert view.result == 0


def test_a_done_run_shows_its_text_for_the_hold_then_closes_the_window_and_reports_success(sw, root):
    job = FakeJob()
    view = build(sw, root, job)
    job.push(make_state("done", status="all done"))

    view.poll()

    assert any("all done" in t for t in visible_texts(root))
    pump(root, sw.DONE_HOLD_MS * 0.3 / 1000, view=view)
    assert alive(root)
    assert pump(root, sw.DONE_HOLD_MS / 1000 + 2, view=view, until=lambda: not alive(root))
    assert view.result == 0


def test_a_cancelled_run_closes_the_window_and_reports_failure_so_the_app_does_not_start(sw, root):
    job = FakeJob()
    view = build(sw, root, job)
    job.push(make_state("cancelled"))

    view.poll()

    assert pump(root, 3, view=view, until=lambda: not alive(root))
    assert view.result == 1


def test_try_again_restarts_the_job_clears_the_details_and_returns_to_the_running_face(sw, sj, root):
    job = FakeJob()
    view = build(sw, root, job)
    box = open_details(root)
    job.push(make_state(), "old line one", "old line two")
    view.poll()
    job.push(failed_state())
    view.poll()
    assert contents(box) == ["old line one", "old line two"]

    find_button(root, sj.TEXT["button_retry"]).invoke()
    view.poll()
    root.update()

    assert job.retry_calls == 1
    assert contents(box) == [""]
    cancel = find_button(root, sj.TEXT["button_cancel"], only_shown=True)
    assert cancel is not None and not is_disabled(cancel)
    assert find_button(root, sj.TEXT["button_retry"], only_shown=True) is None


def focused(root):
    root.update()
    return root.nametowidget(str(root.tk.call("focus", "-lastfor", root)))


@pytest.mark.parametrize("style_name", ["TButton", "Primary.TButton"])
def test_the_buttons_use_a_raised_relief_so_their_edge_and_focus_ring_draw(sw, root, style_name):
    build(sw, root, FakeJob())

    assert str(ttk.Style(root).lookup(style_name, "relief")) == "raised"


def test_a_cancel_that_becomes_disabled_while_stopping_hands_its_focus_to_show_details(sw, sj, root):
    job = FakeJob()
    view = build(sw, root, job)
    find_button(root, sj.TEXT["button_cancel"]).focus_set()
    assert focused(root) is find_button(root, sj.TEXT["button_cancel"])

    job.push(make_state("stopping", status=sj.TEXT["stopping"]))
    view.poll()
    root.update()

    assert is_disabled(find_button(root, sj.TEXT["button_cancel"]))
    assert focused(root) is find_button(root, sj.TEXT["details_show"])


def test_confirming_the_stop_with_yes_leaves_focus_on_show_details_not_the_disabled_cancel(sw, sj, root):
    job = FakeJob()
    confirm = Confirm(True, lambda: job.push(make_state("stopping", status=sj.TEXT["stopping"])))
    build(sw, root, job, confirm)
    find_button(root, sj.TEXT["button_cancel"]).focus_set()

    press_cancel(root)
    root.update()

    assert confirm.calls == 1
    assert is_disabled(find_button(root, sj.TEXT["button_cancel"]))
    assert focused(root) is find_button(root, sj.TEXT["details_show"])


def test_answering_no_to_the_stop_question_returns_focus_to_the_enabled_cancel(sw, sj, root):
    job = FakeJob()
    confirm = Confirm(False, lambda: find_button(root, sj.TEXT["details_show"]).focus_set())
    build(sw, root, job, confirm)

    press_cancel(root)
    root.update()

    cancel = find_button(root, sj.TEXT["button_cancel"])
    assert not is_disabled(cancel)
    assert focused(root) is cancel


def test_the_first_running_face_opens_with_focus_on_show_details_once_the_window_is_mapped(
        sw, sj, spy_tk, tmp_path):
    lay = importlib.import_module("core.bootstrap").layout(tmp_path)
    seen = {}

    class Probe(FakeJob):
        def start(self):
            root = spy_tk.roots[0]

            def look_at_focus():
                seen["mapped"] = bool(root.winfo_ismapped())
                seen["focus"] = focused(root)
                seen["details"] = find_button(root, sj.TEXT["details_show"])
                self.current = make_state("cancelled")

            root.after(300, look_at_focus)
            super().start()

    sw.open_setup_window(lay, "first", lambda *args, **kwargs: Probe(make_state()))

    assert seen["mapped"] is True
    assert seen["details"] is not None
    assert seen["focus"] is seen["details"]


@pytest.mark.parametrize("scaling", [1.0, 1.5, 2.0])
def test_the_busy_bar_is_ten_logical_pixels_thick_at_whatever_the_screen_scale_is(sw, root, scaling):
    root.tk.call("tk", "scaling", scaling)
    view = build(sw, root, FakeJob())

    thickness = ttk.Style(root).lookup("Setup.Horizontal.TProgressbar", "thickness")

    assert int(thickness) == view.px(10)
    assert int(thickness) == round(10 * scaling * 72 / 96)
