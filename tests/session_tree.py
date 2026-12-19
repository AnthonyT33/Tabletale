"""A campaign folder holding every kind of session folder `list_sessions` has to sort."""
import json

EXPECTED = [("S7", "unended"), ("S3", "new"), ("S2", "partial"), ("S4", "new"),
            ("S1", "done"), ("S8", "unended"), ("S6", "partial"), ("S5", "partial")]


def add_session(campaign, name, epoch, ended=True, files=()):
    folder = campaign / "sessions" / name
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"session_start_epoch": epoch, "chunks": {"mic": [], "table": []}}
    if ended is not None:
        manifest["ended"] = ended
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for rel in files:
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    return folder


def build_sl1(campaign):
    add_session(campaign, "S1", 100, files=["for_ai.md"])
    add_session(campaign, "S2", 300, files=["work/table_words.json"])
    add_session(campaign, "S3", 300)
    add_session(campaign, "S4", 200, files=["work/embeddings.npy"])
    add_session(campaign, "S5", 50, files=["transcript.md", "work/mic_segments.json"])
    add_session(campaign, "S6", 60, files=["work/diarization.json"])
    add_session(campaign, "S7", 400, ended=False, files=["for_ai.md"])
    add_session(campaign, "S8", 70, ended="true")
    sessions = campaign / "sessions"
    (sessions / "BAD").mkdir()
    (sessions / "BAD" / "manifest.json").write_text("{not json", encoding="utf-8")
    (sessions / "plain-file.txt").write_text("not a folder", encoding="utf-8")
    (sessions / "NOMANIFEST").mkdir()
    return campaign
