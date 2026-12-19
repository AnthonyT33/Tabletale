"""All behaviour of the Free up space dialog, with no Qt: the view calls these methods and renders `tick`."""
from dataclasses import dataclass

from app.messages import MESSAGES
from app.storage_sizes import format_size
from core.session_storage import StorageError, StorageSize, read_manifest, reclaim_raw_audio, session_size

MODES = ("keep", "merge", "delete")
OPTION_KEYS = {"keep": "reclaim_keep", "merge": "reclaim_merge", "delete": "reclaim_delete"}
RUNNING_KEYS = {"merge": "reclaim_merging", "delete": "reclaim_deleting"}
ERROR_MESSAGES = {"not_processed": "reclaim_not_processed", "manifest_unreadable": "reclaim_manifest_unreadable",
                  "audio_unreadable": "reclaim_audio_unreadable", "no_audio": "reclaim_no_audio",
                  "write_failed": "reclaim_write_failed", "remove_failed": "reclaim_remove_failed"}
CONFIRM = "reclaim_delete_confirm"


def _error_text(error):
    kind = error.kind if isinstance(error, StorageError) else None
    return MESSAGES[ERROR_MESSAGES.get(kind, "reclaim_failed")]


@dataclass(frozen=True)
class ReclaimState:
    phase: str = "loading"
    title: str = ""
    summary: str = ""
    options: tuple = ()
    choice: str = "keep"
    apply_enabled: bool = False
    close_enabled: bool = True
    options_enabled: bool = False
    running: bool = False
    status: str = ""
    modal: str = None
    confirm_text: str = ""


class ReclaimViewModel:
    """`submit(fn)` returns a future with `done()` and `result()`; `on_done(session_dir)` hears of each finished job.

    `read_state(session)` returns `(manifest, raw_audio)` and `measure(session)` a StorageSize;
    `reclaim(session, mode)` merges or deletes the recording and returns the bytes freed.
    """

    def __init__(self, session_dir, *, submit, on_done, reclaim=reclaim_raw_audio, measure=session_size,
                 read_state=read_manifest):
        self._session = session_dir
        self._submit = submit
        self._on_done = on_done
        self._reclaim = reclaim
        self._measure = measure
        self._read_state = read_state
        self._phase = "loading"
        self._future = None
        self._mode = None
        self._raw = None
        self._size = StorageSize(0, 0, 0)
        self._choice = "keep"
        self._status = ""
        self._load()

    def _load(self):
        self._phase = "loading"
        self._future = self._submit(lambda: (self._read_state(self._session)[1], self._measure(self._session)))

    def _offered(self):
        merge = self._raw in ("chunks", "merged") and self._size.chunks > 0
        delete = self._size.chunks + self._size.merged > 0
        return {"keep": True, "merge": merge, "delete": delete}

    def choose(self, mode):
        if mode not in MODES:
            raise ValueError(f"no option {mode!r}")
        if self._phase == "ready" and self._offered()[mode]:
            self._choice = mode

    def apply(self):
        if self._phase != "ready" or self._choice == "keep" or not self._offered()[self._choice]:
            return
        if self._choice == "delete":
            self._phase = "confirm"
        else:
            self._run(self._choice)

    def answer_confirm(self, yes):
        if self._phase != "confirm":
            return
        if yes:
            self._run("delete")
        else:
            self._phase = "ready"

    def _run(self, mode):
        self._mode = mode
        self._phase = "running"
        self._status = MESSAGES[RUNNING_KEYS[mode]]
        self._future = self._submit(lambda: self._reclaim(self._session, mode))

    def request_close(self):
        return self._phase != "running"

    def tick(self):
        if self._future is not None and self._future.done():
            future, self._future = self._future, None
            if self._phase == "loading":
                self._loaded(future)
            elif self._phase == "running":
                self._finished(future)
        return self._state()

    def _loaded(self, future):
        try:
            self._raw, self._size = future.result()
        except Exception as e:
            self._raw, self._size = None, StorageSize(0, 0, 0)
            self._status = _error_text(e)
        self._phase = "ready"

    def _finished(self, future):
        try:
            freed = future.result()
        except Exception as e:
            self._status = _error_text(e)
        else:
            if self._mode == "merge" and freed <= 0:
                self._status = MESSAGES["reclaim_merged_no_saving"]
            else:
                self._status = MESSAGES["reclaim_freed"].format(
                    freed=format_size(freed), left=format_size(self._size.total - freed))
        self._choice = "keep"
        self._on_done(self._session)
        self._load()

    def _state(self):
        offered = self._offered()
        ready = self._phase == "ready"
        name = self._session.name
        if self._phase == "loading":
            summary = MESSAGES["reclaim_working"]
        elif self._raw is None:
            summary = ""
        else:
            summary = MESSAGES["reclaim_summary"].format(
                total=format_size(self._size.total), audio=format_size(self._size.chunks + self._size.merged))
            if not offered["merge"] and not offered["delete"]:
                summary += " " + MESSAGES["reclaim_nothing"]
        notes = {"keep": MESSAGES["reclaim_keep_note"], "merge": MESSAGES["reclaim_merge_note"],
                 "delete": MESSAGES["reclaim_delete_note"].format(
                     size=format_size(self._size.chunks + self._size.merged))}
        return ReclaimState(
            phase=self._phase, title=MESSAGES["reclaim_title"].format(session=name), summary=summary,
            options=tuple((mode, MESSAGES[OPTION_KEYS[mode]], notes[mode], offered[mode]) for mode in MODES),
            choice=self._choice,
            apply_enabled=ready and self._choice != "keep" and offered[self._choice],
            close_enabled=self._phase != "running", options_enabled=ready,
            running=self._phase == "running", status=self._status,
            modal=CONFIRM if self._phase == "confirm" else None,
            confirm_text=MESSAGES[CONFIRM].format(session=name) if self._phase == "confirm" else "")
