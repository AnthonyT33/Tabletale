import os
import string
import subprocess
import sys
from pathlib import Path

import pytest
from processing_fakes import snapshot
from viewer_fakes import KEY, ViewerRig, message

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_loading_lists_every_row_as_a_formatted_line_in_file_order_and_writes_nothing(tmp_path):
    rig = ViewerRig(tmp_path)
    before = snapshot(tmp_path)

    state = rig.vm().state()

    assert state.title == message("viewer_title", session=KEY)
    assert state.intro == message("viewer_intro")
    assert list(state.lines) == [
        "[00:00:00] Quinn: Welcome back, everyone.",
        "[01:02:05] Zed: I open the DOOR.",
        "[01:02:10] Speaker 3: Zoë hides behind the door.",
        "[01:02:55] Ann: We reach the Straße gate.",
        "[01:06:40] Quinn: Another door, Zed?"]
    assert state.empty_text == ""
    assert state.query == ""
    assert tuple(state.matches) == ()
    assert state.current_line == -1
    assert state.match_text == ""
    assert state.nav_enabled is False
    assert state.notice == ""
    assert snapshot(tmp_path) == before
    assert not (rig.session / "clips").exists()


def not_a_file(rig):
    rig.transcript_path.unlink()


def raw(data):
    def apply(rig):
        rig.transcript_path.write_bytes(data)
    return apply


def rows_json(row):
    return raw(f'[{row}]'.encode("utf-8"))


@pytest.mark.parametrize("break_it", [
    pytest.param(not_a_file, id="no-file"),
    pytest.param(raw(b"{not json"), id="bad-json"),
    pytest.param(raw(b'{"start": 0, "speaker": "a", "text": "b"}'), id="top-level-object"),
    pytest.param(raw(b'[[0, "a", "b"]]'), id="row-is-a-list"),
    pytest.param(rows_json('{"start": "1", "speaker": "a", "text": "b"}'), id="start-is-a-string"),
    pytest.param(rows_json('{"start": true, "speaker": "a", "text": "b"}'), id="start-is-a-bool"),
    pytest.param(rows_json('{"start": NaN, "speaker": "a", "text": "b"}'), id="start-is-nan"),
    pytest.param(rows_json('{"start": Infinity, "speaker": "a", "text": "b"}'), id="start-is-infinity"),
    pytest.param(rows_json('{"start": 1, "speaker": 5, "text": "b"}'), id="speaker-is-a-number"),
    pytest.param(rows_json('{"start": 1, "speaker": "a"}'), id="no-text"),
    pytest.param(raw(b"\xff\xfe"), id="not-utf8"),
])
def test_an_unreadable_transcript_is_refused_with_its_reason_and_nothing_is_written(tmp_path, break_it):
    from app.viewer_vm import ViewerUnavailable
    rig = ViewerRig(tmp_path)
    break_it(rig)
    before = snapshot(tmp_path)

    with pytest.raises(ViewerUnavailable) as caught:
        rig.vm()

    assert caught.value.kind == "viewer_unreadable"
    assert snapshot(tmp_path) == before


def test_a_transcript_with_no_rows_still_opens_and_says_there_is_nothing_to_show(tmp_path):
    state = ViewerRig(tmp_path, rows=[]).vm().state()
    assert tuple(state.lines) == ()
    assert state.empty_text == message("viewer_no_lines")


def test_non_ascii_text_loads_when_the_process_locale_is_not_utf8(tmp_path):
    rig = ViewerRig(tmp_path)
    program = (
        "import sys\n"
        "from pathlib import Path\n"
        "from app.viewer_vm import TranscriptViewModel\n"
        "vm = TranscriptViewModel(Path(sys.argv[1]), play_clip=None, read_range=None, write_clip=None)\n"
        "print(ascii(vm.state().lines[2]))\n"
    )
    env = {**os.environ, "PYTHONUTF8": "0", "LC_ALL": "C", "PYTHONCOERCECLOCALE": "0"}
    result = subprocess.run([sys.executable, "-c", program, str(rig.session)], cwd=REPO_ROOT, env=env,
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ascii("[01:02:10] Speaker 3: Zoë hides behind the door.")


def count(current, total):
    return message("viewer_match_count", current=current, total=total)


@pytest.mark.parametrize("query, matches", [
    pytest.param("door", (1, 2, 4), id="case-insensitive-substring"),
    pytest.param("  DoOr  ", (1, 2, 4), id="trimmed-and-any-case"),
    pytest.param("ZOË", (2,), id="non-ascii-upper"),
    pytest.param("STRASSE", (3,), id="casefold-not-lower"),
    pytest.param("zed", (4,), id="speaker-names-are-not-searched"),
    pytest.param("quinn", (), id="speaker-only-word-has-no-match"),
    pytest.param("01:02", (), id="timestamps-are-not-searched"),
    pytest.param("", (), id="empty-query"),
    pytest.param("   ", (), id="blank-query"),
])
def test_a_query_matches_line_text_only_and_selects_the_first_match(tmp_path, query, matches):
    vm = ViewerRig(tmp_path).vm()

    vm.set_query(query)
    state = vm.state()

    assert state.query == query
    assert tuple(state.matches) == matches
    assert state.current_line == (matches[0] if matches else -1)
    assert state.nav_enabled is bool(matches)
    if matches:
        assert state.match_text == count(1, len(matches))
    elif query.strip():
        assert state.match_text == message("viewer_no_matches")
    else:
        assert state.match_text == ""


def test_next_and_previous_wrap_around_and_a_new_query_returns_to_the_first_match(tmp_path):
    vm = ViewerRig(tmp_path).vm()
    vm.set_query("door")

    vm.next_match()
    assert (vm.state().current_line, vm.state().match_text) == (2, count(2, 3))
    vm.next_match()
    assert vm.state().current_line == 4
    vm.next_match()
    assert vm.state().current_line == 1
    vm.previous_match()
    assert vm.state().current_line == 4
    vm.previous_match()
    assert vm.state().current_line == 2
    vm.set_query("DOOR")
    assert vm.state().current_line == 1

    vm.set_query("quinn")
    before = vm.state()
    vm.next_match()
    vm.previous_match()
    assert vm.state() == before


EXPECTED_FIELDS = {
    "viewer_button": set(), "viewer_title": {"session"}, "viewer_intro": set(), "viewer_search": set(),
    "viewer_previous": set(), "viewer_next": set(), "viewer_match_count": {"current", "total"},
    "viewer_no_matches": set(), "viewer_no_lines": set(), "viewer_line": {"time", "speaker", "text"},
    "viewer_unreadable": set(), "viewer_audio_missing": set(), "viewer_clip_failed": {"folder"},
    "viewer_play_failed": set(),
}


def test_every_viewer_message_takes_exactly_its_placeholders_and_names_no_assistant():
    from app.messages import MESSAGES
    for key, expected in EXPECTED_FIELDS.items():
        text = MESSAGES[key]
        fields = {name for _, name, _, _ in string.Formatter().parse(text) if name}
        assert fields == expected, key
        assert "claude" not in text.casefold(), key
        assert text.format(**{f: "x" for f in fields}), key


def test_the_line_message_has_the_fixed_shape_and_the_unreadable_message_names_its_next_step():
    from app.messages import MESSAGES
    assert MESSAGES["viewer_line"].format(time="t", speaker="s", text="x") == "[t] s: x"
    assert MESSAGES["viewer_unreadable"].endswith("Process the session again, then open the transcript.")

