"""Sessions with recorded chunks and the stop-then-hand-over sequence, shared by the process-on-stop tests."""
import json

from session_tree import add_session

ON = {"auto_process": True}


def add_chunked(campaign, name, epoch=150, *, mic=1, table=0, ended=True):
    """A session with that many chunks per track; the default epoch keeps it off the newest row of the tree."""
    folder = add_session(campaign, name, epoch, ended=ended)
    path = folder / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["chunks"] = {
        track: [{"index": i, "file": f"{track}/chunk_{i:05d}.flac", "start": float(i), "duration": 1.0}
                for i in range(count)]
        for track, count in (("mic", mic), ("table", table))}
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def record_and_stop(h, failed=False, name="N", *, folder=None, call=True, **session):
    """A recording of session `name` as the process view-model sees it: on for a tick, off at the Stop."""
    h.recording = True
    h.tick()
    if folder is None:
        folder = add_chunked(h.campaign, name, **session)
    h.recording = False
    if call:
        h.vm.recording_stopped(folder, failed)
    return folder


def text(key, folder):
    from app.messages import MESSAGES
    return MESSAGES[key].format(folder=str(folder), session=folder.name)


def selected_row(state):
    assert state.selected >= 0
    return state.sessions[state.selected]
