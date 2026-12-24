"""The Review suggestions dialog: a thin PySide6 view over MemoryReviewViewModel."""
from contextlib import nullcontext

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QDialog, QHBoxLayout, QListWidgetItem,
                               QPlainTextEdit, QTabWidget, QVBoxLayout, QWidget)

from app.encyclopedia_panel import make_list
from app.memory_review_widgets import (EntryColumn, NameRadio, OnceButton, button, column, label, no_widening,
                                       waiting)
from app.messages import MESSAGES
from app.theme import MIN_SIZES, SPACING
from app.theme_qt import apply_min_size, set_spacing

TICK_MS = 100
ARROW_KEYS = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right)
ENTER_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)


def _breakable(path_text):
    # Qt breaks no line at a path separator: without these a long path is one word that widens the dialog.
    return path_text.replace("\\", "\\\u200b").replace("/", "/\u200b")


class MemoryReviewDialog(QDialog):
    def __init__(self, vm, parent=None):
        super().__init__(parent)
        self.vm = vm
        self._shown = None
        self._rows = None
        self._came_from = None
        self.setModal(True)
        self._build()
        self.resize(*MIN_SIZES["memory_review"])
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(TICK_MS)
        self._sync()
        apply_min_size(self, "memory_review", wrap=True)
        if self._shown.message:
            self.close_button.setFocus()
        else:
            self._focus_suggestions()

    def _focus_suggestions(self):
        (self.suggestions if self._shown.rows else self.tabs.tabBar()).setFocus()

    def _focus_list(self):
        """Focus a list on the visible tab, or the first filter when both entry lists are filtered away."""
        if self.tabs.currentIndex() == 0:
            self._focus_suggestions()
            return
        lists = (side.list for side in (self.first, self.second))
        next((found for found in lists if not found.isHidden()), self.first.filter).setFocus()

    def _build(self):
        self.message = label(role="notice")
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_suggestions(), "")
        self.tabs.addTab(self._build_manual(), MESSAGES["memory_review_merge_tab"])
        self.question = self._build_question()
        self.busy = label()
        self.busy.setProperty("alert", True)
        layout = QVBoxLayout(self)
        set_spacing(layout, "dialog", "md")
        layout.addWidget(self.message)
        layout.addStretch(0)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(self.question, 1)
        layout.addWidget(self.busy)
        layout.addLayout(self._build_footer())
        self._chain_focus()

    def _build_suggestions(self):
        page, layout = column((0, SPACING["md"], 0, 0), SPACING["md"])
        self.intro = label("memory_review_intro")
        self.rows_empty = label(role="empty")
        self.suggestions = make_list()
        self.suggestions.setAccessibleName(MESSAGES["memory_review_tab"].split(" (")[0])
        self.suggestions.currentRowChanged.connect(lambda _: self._show_selected())
        self.hidden = label(role="caption")
        left = QVBoxLayout()
        left.setSpacing(SPACING["sm"])
        left.addWidget(self.rows_empty)
        left.addWidget(self.suggestions, 1)
        left.addWidget(self.hidden)
        left.addStretch(0)
        body = QHBoxLayout()
        body.setSpacing(SPACING["lg"])
        body.addLayout(left, 3)
        body.addWidget(self._build_answers(), 2)
        layout.addWidget(self.intro)
        layout.addLayout(body, 1)
        return page

    def _build_answers(self):
        """One pair of buttons for the selected suggestion, above its details so they never move."""
        self.answers, layout = column(spacing=SPACING["sm"])
        self.merge_row = button("memory_review_merge_ask", self._ask_row, "primary")
        self.second_answer = OnceButton(MESSAGES["memory_review_not_same"])
        self.second_answer.setAutoDefault(False)
        self.second_answer.clicked.connect(lambda _=False: self._dismiss())
        self.second_answer.ensurePolished()
        widths = []
        for key in ("memory_review_dismiss", "memory_review_not_same"):
            self.second_answer.setText(MESSAGES[key])
            widths.append(self.second_answer.sizeHint().width())
        self.second_answer.setMinimumWidth(max(widths))
        buttons = QHBoxLayout()
        buttons.setSpacing(SPACING["sm"])
        buttons.addWidget(self.merge_row)
        buttons.addWidget(self.second_answer)
        buttons.addStretch(1)
        self.info_only = label("memory_review_info_only", "caption")
        self.details_title = label("memory_review_details", "caption")
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.details.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.details.setTabChangesFocus(True)
        self.details.setAccessibleName(MESSAGES["memory_review_details"])
        layout.addLayout(buttons)
        layout.addWidget(self.info_only)
        layout.addWidget(self.details_title)
        layout.addWidget(self.details, 1)
        layout.addStretch(0)
        return self.answers

    def _build_manual(self):
        page, layout = column((0, SPACING["md"], 0, 0), SPACING["md"])
        layout.addWidget(label("memory_review_manual_intro"))
        self.first = EntryColumn("memory_review_first", self._pick_first)
        self.second = EntryColumn("memory_review_second", self._pick_second)
        columns = QHBoxLayout()
        columns.setSpacing(SPACING["lg"])
        for side in (self.first, self.second):
            columns.addWidget(side.widget, 1)
            side.filter.installEventFilter(self)
        layout.addLayout(columns, 1)
        self.merge_picked = button("memory_review_merge_ask", self._ask_picked, "primary")
        layout.addWidget(self.merge_picked, 0, Qt.AlignmentFlag.AlignRight)
        return page

    def _build_question(self):
        page, layout = column(spacing=SPACING["md"])
        layout.addWidget(label("memory_review_question", "heading"))
        choices, stack = column(spacing=SPACING["xs"])
        group = QButtonGroup(self)
        self.radios = (NameRadio(), NameRadio())
        for index, radio in enumerate(self.radios):
            radio.clicked.connect(lambda _checked, index=index: self._keep(index))
            radio.installEventFilter(self)
            group.addButton(radio)
            stack.addWidget(radio)
        self.preview = no_widening(label())
        self.warning = no_widening(label())
        self.warning.setProperty("alert", True)
        layout.addWidget(choices)
        layout.addWidget(self.preview)
        layout.addWidget(self.warning)
        layout.addWidget(label("memory_review_copy_first", "caption"))
        layout.addStretch(1)
        return page

    def _build_footer(self):
        self.notice = no_widening(label(role="notice"))
        self.confirm = button("memory_review_confirm", self._confirm, "primary")
        self.cancel = button("memory_review_cancel", self._cancel)
        self.close_button = button("local_ai_close", self.reject)
        row = QHBoxLayout()
        set_spacing(row, gap="sm")
        row.addWidget(self.notice, 1)
        row.addStretch(0)
        for way_out in (self.confirm, self.cancel, self.close_button):
            row.addWidget(way_out)
        return row

    def _chain_focus(self):
        chain = (self.tabs.tabBar(), self.suggestions, self.merge_row, self.second_answer, self.details,
                 self.first.filter, self.first.list, self.second.filter, self.second.list, self.merge_picked,
                 *self.radios, self.confirm, self.cancel, self.close_button)
        for before, after in zip(chain, chain[1:]):
            QWidget.setTabOrder(before, after)

    def _tick(self):
        with waiting() if self.vm.job_ended() else nullcontext():
            self.vm.tick()
        self._sync()

    def _act(self, call):
        call()
        self._sync()

    def _sync(self):
        state = self.vm.state()
        if state == self._shown:
            return
        self._shown = state
        self.setWindowTitle(state.title)
        asking = state.question is not None
        focused = self.focusWidget()
        self.message.setText(_breakable(state.message))
        self.message.setVisible(bool(state.message))
        self.tabs.setVisible(not state.message and not asking)
        self.question.setVisible(asking)
        self.busy.setText(state.busy_note)
        self.busy.setVisible(bool(state.busy_note))
        self.notice.setText(_breakable(state.notice))
        self.notice.setVisible(bool(state.notice))
        self.confirm.setVisible(asking)
        self.cancel.setVisible(asking)
        self.close_button.setVisible(not asking)
        self._show_rows(state)
        self._show_entries(state)
        if asking:
            self._show_question(state.question)
        self._enable(state, focused)

    def _show_rows(self, state):
        """Rebuild the suggestions only when they changed, keeping the selection and the scroll position."""
        self.tabs.setTabText(0, MESSAGES["memory_review_tab"].format(count=len(state.rows)))
        self.hidden.setText(MESSAGES["memory_review_hidden"].format(count=state.hidden))
        self.hidden.setVisible(state.hidden > 0)
        if state.rows == self._rows:
            return
        old_rows, old_row = self._rows or (), self.suggestions.currentRow()
        self._rows = state.rows
        texts = [row.text for row in state.rows]
        for widget, visible in ((self.intro, bool(texts)), (self.suggestions, bool(texts)),
                                (self.answers, bool(texts)), (self.rows_empty, not texts)):
            widget.setVisible(visible)
        self.rows_empty.setText(state.rows_empty)
        scroll = self.suggestions.verticalScrollBar().value()
        self.suggestions.blockSignals(True)
        self.suggestions.clear()
        for text in texts:
            self.suggestions.addItem(QListWidgetItem(text))
        row = self._row_to_select(texts, old_rows, old_row)
        self.suggestions.setCurrentRow(row)
        self.suggestions.blockSignals(False)
        if row >= 0:
            self.suggestions.verticalScrollBar().setValue(scroll)
            self.suggestions.scrollToItem(self.suggestions.item(row), QAbstractItemView.ScrollHint.EnsureVisible)
        self._show_selected()

    @staticmethod
    def _row_to_select(texts, old_rows, old_row):
        """The same suggestion where it is still listed, else the one now in its place."""
        if not texts:
            return -1
        if not 0 <= old_row < len(old_rows):
            return 0
        same = [i for i, text in enumerate(texts) if text == old_rows[old_row].text]
        return min(same, key=lambda i: abs(i - old_row)) if same else min(old_row, len(texts) - 1)

    def _selected(self):
        row = self.suggestions.currentRow()
        return self._rows[row] if 0 <= row < len(self._rows or ()) else None

    def _show_selected(self):
        row = self._selected()
        if row is None:
            return
        self.second_answer.setText(MESSAGES["memory_review_not_same" if row.mergeable else "memory_review_dismiss"])
        self.info_only.setVisible(not row.mergeable)
        self.details.setPlainText("\n".join(row.details))
        self.details.setVisible(bool(row.details))
        self.details_title.setVisible(bool(row.details))
        self.merge_row.setEnabled(row.mergeable and not self._shown.busy_note)

    def _show_entries(self, state):
        self.first.show_entries(state.first, state.first_selected)
        if state.first_selected < 0:
            reason = MESSAGES["memory_review_pick_first"]
        else:
            reason = "" if state.second else MESSAGES["memory_review_no_second"]
        self.second.show_entries(state.second, state.second_selected, reason)

    def _show_question(self, question):
        for index, (radio, name) in enumerate(zip(self.radios, question.names)):
            radio.set_label(name)
            radio.setChecked(index == question.keep)
            # Qt would Tab from outside the pair to its first radio, checked or not
            radio.setFocusPolicy(Qt.FocusPolicy.StrongFocus if radio.isChecked() else Qt.FocusPolicy.ClickFocus)
        self.preview.setText(question.preview)
        self.warning.setText(question.warning)
        self.warning.setVisible(bool(question.warning))

    def _enable(self, state, focused):
        """While a job runs nothing can be merged or dismissed; focus leaves a button before it is disabled."""
        free = not state.busy_note
        row = self._selected()
        enabled = {self.merge_row: free and row is not None and row.mergeable,
                   self.second_answer: free, self.merge_picked: free and state.manual_enabled,
                   self.confirm: free}
        if focused in enabled and not enabled[focused]:
            if state.question is not None:
                self.cancel.setFocus()
            else:
                self._focus_list()
        for widget, on in enabled.items():
            widget.setEnabled(on)

    def _ask_row(self):
        self._ask(lambda: self.vm.ask_merge(self.suggestions.currentRow()), self.merge_row)

    def _ask_picked(self):
        self._ask(self.vm.ask_manual, self.merge_picked)

    def _ask(self, call, came_from):
        self._came_from = came_from
        self._act(call)
        if self._shown.question is not None:
            self.radios[self._shown.question.keep].setFocus()

    def _keep(self, index):
        self._act(lambda: self.vm.keep(index))

    def _cancel(self):
        self._act(self.vm.cancel)
        if self._came_from.isEnabled():
            self._came_from.setFocus()
        else:
            self._focus_list()

    def _confirm(self):
        with waiting():
            self.vm.confirm()
            self._sync()
        if self._shown.question is not None:
            return
        if self.tabs.currentIndex() == 1:
            self.first.filter.clear()
            self.second.filter.clear()
            self.first.filter.setFocus()
        else:
            self._focus_suggestions()

    def _dismiss(self):
        self._act(lambda: self.vm.dismiss(self.suggestions.currentRow()))
        if not self._shown.rows:
            self._focus_suggestions()

    def _pick_first(self, index):
        before = self._shown.first_selected
        self.vm.pick_first(index)
        if index != before:
            self.second.filter.clear()
        self._sync()

    def _pick_second(self, index):
        self._act(lambda: self.vm.pick_second(index))

    def done(self, result):
        self.timer.stop()
        super().done(result)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.KeyPress:
            if watched in self.radios and event.key() in ARROW_KEYS:
                # Qt moves between radios by position, so only some arrows work on two stacked rows
                other = self.radios[1 - self.radios.index(watched)]
                other.setFocus()
                other.click()
                return True
            if event.key() in (Qt.Key.Key_Down, *ENTER_KEYS):
                for side in (self.first, self.second):
                    if watched is side.filter:
                        side.pick_top()
                        return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        # Esc is handled here because the title bar's X also calls reject(), and X must always close
        if event.key() == Qt.Key.Key_Escape:
            if self._shown.question is not None:
                self._cancel()
            else:
                self.reject()
        elif event.key() in ENTER_KEYS:
            event.accept()  # Enter must never merge or dismiss
        else:
            super().keyPressEvent(event)
