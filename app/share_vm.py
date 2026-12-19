"""All behaviour of the Share dialog, with no Qt: the view calls these methods and renders `tick`."""
from dataclasses import dataclass
from pathlib import Path

from app.messages import MESSAGES
from app.storage_sizes import format_size
from core.session_storage import StorageError, read_manifest, session_size
from core.share_bundle import build_share_bundle

ERROR_MESSAGES = {"not_processed": "share_not_processed", "manifest_unreadable": "share_manifest_unreadable",
                  "bundle_failed": "share_bundle_failed"}


@dataclass(frozen=True)
class ShareState:
    title: str = ""
    include_enabled: bool = False
    include_checked: bool = False
    include_label: str = ""
    note: str = ""
    save_enabled: bool = False
    close_enabled: bool = True
    running: bool = False
    status: str = ""


class ShareViewModel:
    """`submit(fn)` returns a future with `done()` and `result()`; `default_dir` is where the file name is suggested.

    `read_state(session)` returns `(manifest, raw_audio)`, `measure(session)` a StorageSize and
    `build(session, out_path, include_audio=)` writes the zip.
    """

    def __init__(self, session_dir, *, submit, default_dir, build=build_share_bundle, measure=session_size,
                 read_state=read_manifest):
        self._session = session_dir
        self._submit = submit
        self._default_dir = Path(default_dir)
        self._build = build
        self._phase = "loading"
        self._future = self._submit(lambda: (read_state(session_dir)[1], measure(session_dir)))
        self._raw = None
        self._audio = 0
        self._unknown = False
        self._include = False
        self._out = None
        self._status = ""

    def suggested_path(self):
        return self._default_dir / f"{self._session.name}.zip"

    def _has_audio(self):
        return self._raw in ("chunks", "merged") and self._audio > 0

    def set_include(self, on):
        if self._phase == "ready" and self._has_audio():
            self._include = bool(on)

    def save(self, path):
        if not path or self._phase != "ready":
            return
        out = Path(path)
        if out.suffix.lower() != ".zip":
            out = out.with_name(out.name + ".zip")
        include = self._include
        self._out = out
        self._phase = "packing"
        self._status = MESSAGES["share_packing"]
        self._future = self._submit(lambda: self._build(self._session, out, include_audio=include))

    def request_close(self):
        return self._phase != "packing"

    def tick(self):
        if self._future is not None and self._future.done():
            future, self._future = self._future, None
            if self._phase == "loading":
                self._loaded(future)
            elif self._phase == "packing":
                self._packed(future)
        return self._state()

    def _loaded(self, future):
        try:
            self._raw, size = future.result()
            self._audio = size.chunks + size.merged
        except Exception:
            self._raw, self._unknown = None, True
        self._phase = "ready"

    def _packed(self, future):
        self._phase = "ready"
        try:
            future.result()
        except Exception as e:
            kind = e.kind if isinstance(e, StorageError) else None
            self._status = MESSAGES[ERROR_MESSAGES.get(kind, "share_failed")]
            return
        fields = {"file": self._out.name, "folder": str(self._out.parent)}
        try:
            size = format_size(self._out.stat().st_size)
        except OSError:
            self._status = MESSAGES["share_saved_no_size"].format(**fields)
        else:
            self._status = MESSAGES["share_saved"].format(size=size, **fields)

    def _note(self):
        if self._unknown:
            return MESSAGES["share_include_unknown"]
        if self._raw == "deleted":
            return MESSAGES["share_include_deleted"]
        if self._raw in ("chunks", "merged") and self._audio == 0:
            return MESSAGES["share_include_none"]
        return ""

    def _state(self):
        label = (MESSAGES["share_include"].format(size=format_size(self._audio)) if self._has_audio()
                 else MESSAGES["share_include_off"])
        return ShareState(
            title=MESSAGES["share_title"].format(session=self._session.name), include_enabled=self._phase == "ready" and self._has_audio(),
            include_checked=self._include, include_label=label, note=self._note(),
            save_enabled=self._phase == "ready", close_enabled=self._phase != "packing",
            running=self._phase == "packing", status=self._status)
