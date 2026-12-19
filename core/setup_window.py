"""The first-run setup window: a small tkinter view over a SetupJob. tkinter is imported only inside functions."""
import sys

from core.bootstrap import SetupWindowUnavailable
from core.setup_job import DETAIL_LINES, TEXT, SetupJob

APP_USER_MODEL_ID = "Tabletale.App"
POLL_MS = 100
DONE_HOLD_MS = 1000
WIDTH = 560
INNER = 512
TASKBAR_ALLOWANCE = 80

COLOURS = {
    "window": "#17130E",
    "surface": "#221C15",
    "field": "#100D0A",
    "control": "#2F281F",
    "control_hover": "#3B3227",
    "control_pressed": "#28221A",
    "divider": "#3D3329",
    "divider_gold": "#6B5530",
    "edge": "#7A6A55",
    "text": "#EDE3D1",
    "text_muted": "#B5A68D",
    "text_disabled": "#857868",
    "gold": "#D8B25C",
    "gold_hover": "#E6C479",
    "gold_pressed": "#B8944A",
    "on_gold": "#1B150C",
    "teal": "#5CC2B5",
    "teal_deep": "#2A6E67",
    "notice_bg": "#2E2414",
}

_FONTS = {
    "heading": (("Georgia", "Cambria", "Segoe UI"), 20, "bold"),
    "body": (("Segoe UI", "Tahoma"), 11, "normal"),
    "strong": (("Segoe UI", "Tahoma"), 11, "bold"),
    "caption": (("Segoe UI", "Tahoma"), 10, "normal"),
    "details": (("Consolas", "Courier New"), 10, "normal"),
}


def centre(screen_w, screen_h, w, h):
    """The top-left corner that puts a w by h window in the middle of the screen, never off the top left."""
    return max(0, (screen_w - w) // 2), max(0, (screen_h - h) // 2)


class SetupWindow:
    """Shows a job's state: faces for running, stopping, done and failed, and a live details box."""

    def __init__(self, root, job, confirm):
        import tkinter
        from tkinter import font, ttk
        self._tk, self._ttk = tkinter, ttk
        self._root, self._job, self._confirm = root, job, confirm
        self.result = 1
        self._closed = False
        self._confirming = False
        self._done_scheduled = False
        self._phase = None
        self._shown = None
        self._details_open = False
        self._moving = False
        self._scale = root.winfo_fpixels("1i") / 96
        families = set(font.families(root))
        self._fonts = {name: (next((f for f in names if f in families), names[-1]), size, weight)
                       for name, (names, size, weight) in _FONTS.items()}
        root.title("Tabletale")
        root.resizable(False, False)
        root.configure(bg=COLOURS["window"])
        self._style()
        self._build(font)
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.bind("<Escape>", lambda event: self._on_close())
        self._details_button.focus_set()
        self._fit()

    def px(self, value):
        return round(value * self._scale)

    def _style(self):
        c, px, f = COLOURS, self.px, self._fonts
        style = self._ttk.Style(self._root)
        style.theme_use("clam")
        style.configure("TButton", background=c["control"], foreground=c["text"], bordercolor=c["edge"],
                        lightcolor=c["control"], darkcolor=c["control"], font=f["body"],
                        padding=(px(13), px(7)), focusthickness=0, relief="raised")
        style.map("TButton",
                  background=[("disabled", c["surface"]), ("pressed", c["control_pressed"]),
                              ("active", c["control_hover"])],
                  foreground=[("disabled", c["text_disabled"])],
                  bordercolor=[("disabled", c["divider"]), ("focus", c["teal"]), ("active", c["text_muted"])],
                  lightcolor=[("disabled", c["surface"]), ("focus", c["teal"]),
                              ("pressed", c["control_pressed"]), ("active", c["control_hover"])],
                  darkcolor=[("disabled", c["surface"]), ("focus", c["teal"]),
                             ("pressed", c["control_pressed"]), ("active", c["control_hover"])],
                  focuscolor=[("!disabled", c["control"])])
        style.configure("Primary.TButton", background=c["gold"], foreground=c["on_gold"],
                        bordercolor=c["gold_pressed"], lightcolor=c["gold"], darkcolor=c["gold"],
                        font=f["strong"], padding=(px(17), px(7)), relief="raised")
        style.map("Primary.TButton",
                  background=[("disabled", c["surface"]), ("pressed", c["gold_pressed"]),
                              ("active", c["gold_hover"])],
                  foreground=[("disabled", c["text_disabled"]), ("!disabled", c["on_gold"])],
                  bordercolor=[("disabled", c["divider_gold"]), ("focus", c["text"])],
                  lightcolor=[("disabled", c["surface"]), ("focus", c["text"]),
                              ("pressed", c["gold_pressed"]), ("active", c["gold_hover"])],
                  darkcolor=[("disabled", c["surface"]), ("focus", c["text"]),
                             ("pressed", c["gold_pressed"]), ("active", c["gold_hover"])],
                  focuscolor=[("!disabled", c["gold"])])
        style.configure("Setup.Horizontal.TProgressbar", troughcolor=c["field"], background=c["teal"],
                        bordercolor=c["edge"], lightcolor=c["teal"], darkcolor=c["teal"], thickness=px(10))
        bar = "Setup.Vertical.TScrollbar"
        style.layout(bar, [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.configure(bar, troughcolor=c["field"], background=c["edge"], bordercolor=c["field"],
                        lightcolor=c["edge"], darkcolor=c["edge"], gripcount=0, arrowsize=px(12))
        style.map(bar, background=[("active", c["text_muted"])])

    def _label(self, parent, font, colour, wrap=INNER, **options):
        return self._tk.Label(parent, bg=options.pop("bg", COLOURS["window"]), fg=COLOURS[colour],
                              font=self._fonts[font], justify="left", anchor="w",
                              wraplength=self.px(wrap), **options)

    def _build(self, font):
        tk, ttk, c, px = self._tk, self._ttk, COLOURS, self.px
        page = tk.Frame(self._root, bg=c["window"], padx=px(24), pady=px(24))
        page.pack(fill="both", expand=True)
        page.grid_columnconfigure(0, weight=1)
        self._heading = self._label(page, "heading", "gold")
        self._heading.grid(row=0, column=0, sticky="ew")
        tk.Frame(page, height=max(1, round(self._scale)), bg=c["divider_gold"]).grid(
            row=1, column=0, sticky="ew", pady=(px(6), 0))
        self._intro = self._label(page, "body", "text")
        self._intro.grid(row=2, column=0, sticky="ew", pady=(px(12), 0))

        self._progress = tk.Frame(page, bg=c["window"])
        self._progress.grid(row=3, column=0, sticky="ew", pady=(px(20), 0))
        self._progress.grid_columnconfigure(1, weight=1)
        self._step = self._label(self._progress, "caption", "text_muted", wrap=px(120))
        self._step.grid(row=0, column=0, padx=(0, px(12)))
        self._progress.grid_columnconfigure(
            0, minsize=font.Font(root=self._root, font=self._fonts["caption"]).measure(
                TEXT["step_count"].format(n=3)))
        # clam sizes the bar from its own element and ignores the style's thickness, so the holder sets the height
        holder = tk.Frame(self._progress, height=px(16), bg=c["window"])
        holder.grid(row=0, column=1, sticky="ew")
        holder.grid_propagate(False)
        self._bar = ttk.Progressbar(holder, style="Setup.Horizontal.TProgressbar",
                                    mode="indeterminate", maximum=100)
        self._bar.place(x=0, y=0, relwidth=1, relheight=1)
        self._status = self._label(page, "strong", "text")
        self._status.grid(row=4, column=0, sticky="ew", pady=(px(8), 0))
        page.grid_rowconfigure(4, minsize=px(40))

        self._notice = self._label(page, "strong", "text", wrap=INNER - 26, bg=c["notice_bg"],
                                   padx=px(12), pady=px(8), highlightthickness=1,
                                   highlightbackground=c["gold"], highlightcolor=c["gold"])
        self._notice.grid(row=5, column=0, sticky="ew", pady=(px(20), 0))
        self._path = self._text(page, "caption", c["window"], c["text_muted"], c["window"], height=1,
                                wrap="word", padx=0, pady=0)
        self._path.grid(row=6, column=0, sticky="ew", pady=(px(8), 0))

        self._box = tk.Frame(page, bg=c["window"])
        self._box.grid(row=7, column=0, sticky="ew", pady=(px(12), 0))
        self._box.grid_columnconfigure(0, weight=1)
        self._details = self._text(self._box, "details", c["field"], c["text_muted"], c["edge"], height=10,
                                   wrap="char", padx=px(8), pady=px(6))
        self._details.grid(row=0, column=0, sticky="ew")
        self._details.bind("<FocusIn>", lambda e: self._details.configure(highlightthickness=2, padx=px(7)))
        self._details.bind("<FocusOut>", lambda e: self._details.configure(highlightthickness=1, padx=px(8)))
        scroll = ttk.Scrollbar(self._box, style="Setup.Vertical.TScrollbar", orient="vertical",
                               command=self._details.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self._details.configure(yscrollcommand=scroll.set)

        row = tk.Frame(page, bg=c["window"])
        row.grid(row=8, column=0, sticky="ew", pady=(px(20), 0))
        row.grid_columnconfigure(1, weight=1)
        self._details_button = ttk.Button(row, text=TEXT["details_show"], command=self._toggle)
        self._details_button.grid(row=0, column=0)
        right = tk.Frame(row, bg=c["window"])
        right.grid(row=0, column=2)
        self._retry = ttk.Button(right, text=TEXT["button_retry"], style="Primary.TButton",
                                 command=self._on_retry)
        self._close = ttk.Button(right, text=TEXT["button_close"], command=lambda: self._finish(1))
        self._cancel = ttk.Button(right, text=TEXT["button_cancel"], command=self._ask_stop)
        self._retry.grid(row=0, column=0, padx=(0, px(8)))
        self._close.grid(row=0, column=1)
        self._cancel.grid(row=0, column=2)
        for button in (self._details_button, self._retry, self._close):
            for key in ("<Return>", "<KP_Enter>"):
                button.bind(key, lambda event: event.widget.invoke())
        self._box.grid_remove()
        self._page = page

    def _text(self, parent, font, bg, fg, ring, height, wrap, padx, pady):
        c = COLOURS
        return self._tk.Text(
            parent, width=1, height=height, wrap=wrap, relief="flat", borderwidth=0, bg=bg, fg=fg,
            font=self._fonts[font], padx=padx, pady=pady, selectbackground=c["teal_deep"],
            selectforeground=c["text"], inactiveselectbackground=c["teal_deep"], highlightthickness=1,
            highlightbackground=ring, highlightcolor=c["teal"], takefocus=1, state="disabled")

    def _set_text(self, box, text):
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.insert("1.0", text)
        box.configure(state="disabled")

    @staticmethod
    def _set(label, text):
        if str(label.cget("text")) != text:
            label.configure(text=text)

    def place_centred(self):
        """Move the window to the middle of the screen; done once, when it opens."""
        root = self._root
        root.update_idletasks()
        width, height = self.px(WIDTH), root.winfo_reqheight()
        x, y = centre(root.winfo_screenwidth(), root.winfo_screenheight(), width, height)
        root.geometry(f"{width}x{height}+{x}+{y}")

    def _fit(self):
        root = self._root
        root.update_idletasks()
        width, height = self.px(WIDTH), root.winfo_reqheight()
        limit = root.winfo_screenheight() - self.px(TASKBAR_ALLOWANCE)
        if root.winfo_ismapped() and root.winfo_y() + height > limit:
            x, y = root.winfo_x(), max(0, limit - height)
            root.geometry(f"{width}x{height}+{x}+{y}")
        else:
            root.geometry(f"{width}x{height}")

    def poll(self):
        if self._closed or self._confirming:
            return
        state, lines = self._job.drain()
        if lines:
            self._append(lines)
        self._apply(state)

    def tick(self):
        """Poll, then ask Tk to call this again; used by the real window only."""
        self.poll()
        if not self._closed:
            self._root.after(POLL_MS, self.tick)

    def _append(self, lines):
        box = self._details
        at_bottom = box.yview()[1] >= 0.999
        box.configure(state="normal")
        separator = "\n" if box.index("end-1c") != "1.0" else ""
        box.insert("end", separator + "\n".join(lines))
        excess = int(box.index("end-1c").split(".")[0]) - DETAIL_LINES
        if excess > 0:
            box.delete("1.0", f"{excess + 1}.0")
        box.configure(state="disabled")
        if at_bottom:
            box.see("end")

    def _apply(self, state):
        self._set(self._heading, state.title)
        self._set(self._intro, state.intro)
        self._set(self._step, state.step_label)
        self._set(self._status, state.status)
        if state.phase == "cancelled":
            self._finish(1)
            return
        face = (state.phase, state.message, state.log_path)
        if face != self._shown:
            self._shown = face
            self._phase = state.phase
            self._show_face(state)
            self._fit()
        if state.phase == "done" and not self._done_scheduled:
            self._done_scheduled = True
            self._root.after(DONE_HOLD_MS, lambda: self._finish(0))

    def _show_face(self, state):
        phase = state.phase
        failed = phase == "failed"
        for widget in (self._progress, self._status):
            widget.grid_remove() if failed else widget.grid()
        self._page.grid_rowconfigure(4, minsize=0 if failed else self.px(40))
        if failed:
            self._stop_bar()
            self._notice.configure(text=state.message)
            self._notice.grid()
            if state.log_path:
                self._set_text(self._path, TEXT["log_saved"].format(path=state.log_path))
                self._path.grid()
                self._root.update_idletasks()
                shown = self._path.count("1.0", "end", "displaylines")
                shown = shown[0] if isinstance(shown, tuple) else shown
                self._path.configure(height=min(4, max(1, shown or 1)))
            else:
                self._path.grid_remove()
            self._retry.grid()
            self._close.grid()
            self._cancel.grid_remove()
            self._retry.focus_set()
            return
        self._notice.grid_remove()
        self._path.grid_remove()
        self._retry.grid_remove()
        self._close.grid_remove()
        self._cancel.grid()
        if phase == "done":
            self._stop_bar()
            self._bar.configure(mode="determinate", value=100)
        elif not self._moving:
            self._bar.configure(mode="indeterminate", value=0)
            self._bar.start(20)
            self._moving = True
        self._cancel.state(["!disabled"] if phase == "running" else ["disabled"])
        if phase != "running" and self._focus_is(self._cancel):
            self._details_button.focus_set()

    def _focus_is(self, widget):
        return str(self._root.tk.call("focus", "-lastfor", self._root)) == str(widget)

    def focus_first(self):
        """Put keyboard focus on the first button; call once the window is shown, since a hidden window ignores focus."""
        self._root.update_idletasks()
        self._details_button.focus_set()

    def _stop_bar(self):
        self._bar.stop()
        self._moving = False

    def _toggle(self):
        self._details_open = not self._details_open
        if self._details_open:
            self._box.grid()
            self._details.see("end")
        else:
            self._box.grid_remove()
        self._details_button.configure(text=TEXT["details_hide" if self._details_open else "details_show"])
        self._fit()

    def _on_retry(self):
        if not self._job.retry():
            return
        self._set_text(self._details, "")
        self._shown = None
        self._details_button.focus_set()
        self.poll()

    def _ask_stop(self):
        if self._phase != "running":
            return
        self._confirming = True
        try:
            yes = self._confirm()
        finally:
            self._confirming = False
        if yes:
            self._job.cancel()
            self.poll()
        else:
            self._cancel.focus_set()

    def _on_close(self):
        if self._closed:
            return
        if self._phase == "failed":
            self._finish(1)
        elif self._phase == "running":
            self._ask_stop()

    def _finish(self, code):
        if self._closed:
            return
        self._closed = True
        self.result = code
        try:
            self._bar.stop()
            self._root.destroy()
        except self._tk.TclError:
            pass


def _set_process_identity():
    if sys.platform != "win32":
        return
    import ctypes
    for call in (lambda: ctypes.windll.shcore.SetProcessDpiAwareness(1),
                 lambda: ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)):
        try:
            call()
        except (OSError, AttributeError):
            pass


def _ask_to_stop(root):
    from tkinter import messagebox
    return lambda: messagebox.askyesno(TEXT["confirm_title"], TEXT["confirm_body"], icon="warning",
                                       default="no", parent=root)


def open_setup_window(lay, mode, job_factory=SetupJob):
    """Show the setup window and run setup in it; returns 0 when setup finished and 1 otherwise."""
    _set_process_identity()
    try:
        import ctypes.wintypes  # noqa: F401  (loaded before the worker thread needs them)
        import tkinter
        from tkinter import font, messagebox, ttk  # noqa: F401
    except ImportError as exc:
        raise SetupWindowUnavailable(str(exc)) from exc
    try:
        root = tkinter.Tk()
    except tkinter.TclError as exc:
        raise SetupWindowUnavailable(str(exc)) from exc
    root.withdraw()
    try:
        root.iconbitmap(default=str(lay.icon))
    except tkinter.TclError:
        pass
    job = job_factory(lay, mode)
    try:
        view = SetupWindow(root, job, _ask_to_stop(root))
        view.poll()
        view.place_centred()
    except tkinter.TclError as exc:
        root.destroy()
        raise SetupWindowUnavailable(str(exc)) from exc
    root.deiconify()
    view.focus_first()
    job.start()
    root.after(POLL_MS, view.tick)
    root.mainloop()
    return view.result
