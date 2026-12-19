"""Pack a processed session into one zip to share with the players."""
import os
import zipfile
from pathlib import Path

from core.memory_store import CampaignMemoryError, load_log
from core.session import MANIFEST, SESSIONS_DIR, TRACKS
from core.session_storage import StorageError, is_regular, listed_chunk, read_manifest


def _summary(session):
    if session.parent.name != SESSIONS_DIR:
        return None
    try:
        entries = load_log(session.parent.parent)
    except (CampaignMemoryError, OSError):
        return None
    return next((e.summary for e in entries if e.session == session.name and e.summary.strip()), None)


def _members(session, include_audio):
    """[(zip path relative to the session, source file or bytes)] in write order."""
    members = [("transcript.md", session / "transcript.md")]
    notes = session / "session_notes.md"
    if is_regular(notes) and notes.read_bytes().decode("utf-8", errors="replace").strip():
        members.append(("session_notes.md", notes))
    summary = _summary(session)
    if summary is not None:
        members.append(("summary.md", (summary + "\n").encode("utf-8")))
    if is_regular(session / "for_ai.md"):
        members.append(("for_ai.md", session / "for_ai.md"))
    if include_audio:
        members.extend(_audio_members(session))
    return members


def _audio_members(session):
    manifest, state = read_manifest(session)
    if state == "deleted":
        return []
    found = [(MANIFEST, session / MANIFEST)]
    if state == "merged":
        found += [(f"{t}.flac", session / f"{t}.flac") for t in TRACKS if is_regular(session / f"{t}.flac")]
    else:
        for track in TRACKS:
            for entry in manifest.get("chunks", {}).get(track, []):
                path = listed_chunk(session, track, entry)
                if path is not None:
                    found.append((f"{track}/{path.name}", path))
    return found


def build_share_bundle(session_dir, out_path, include_audio=False):
    """Write the zip at out_path atomically; returns the member names in write order."""
    session, out = Path(session_dir), Path(out_path)
    if not is_regular(session / "transcript.md"):
        raise StorageError("not_processed")
    members = _members(session, include_audio)
    part = out.with_name(out.name + ".part")
    names = tuple(f"{session.name}/{rel}" for rel, _ in members)
    try:
        part.unlink(missing_ok=True)
        with zipfile.ZipFile(part, "w") as zf:
            for name, (rel, source) in zip(names, members):
                kind = zipfile.ZIP_STORED if rel.endswith(".flac") else zipfile.ZIP_DEFLATED
                if isinstance(source, bytes):
                    zf.writestr(name, source, compress_type=kind)
                else:
                    zf.write(source, name, compress_type=kind)
        os.replace(part, out)
    except (OSError, zipfile.BadZipFile) as e:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise StorageError("bundle_failed") from e
    return names
