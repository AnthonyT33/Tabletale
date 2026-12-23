import io
import random
import re
import string
from pathlib import Path

import pytest
from storage_fakes import symlink_or_skip

BODY = "Zq8Lm2Xv5Rt9Bn4Wc7Hj1Kd6Fy3Gs0Pa8UeQr5"
TOKEN = BODY[:34]
HEADER = "== app.process_job started 2026-12-19 20:15:00 =="
MARKER = re.compile(r"^== (\d+) lines left out ==$")


def lines_of(path):
    text = path.read_bytes().decode("utf-8")
    if not text:
        return []
    assert text.endswith("\n")
    return text[:-1].split("\n")


def from_text(text):
    return io.TextIOWrapper(io.BytesIO(text.encode("utf-8")), encoding="utf-8")


def numbered_lines(total_bytes, seed=7):
    rng = random.Random(seed)
    lines, size, number = [], 0, 0
    while size < total_bytes:
        length = rng.randint(10, 3000)
        body = "".join(rng.choices(string.ascii_letters + string.digits, k=length - 8))
        lines.append(f"{number:07d}-{body}")
        size += length + 1
        number += 1
    return lines


def write_all(log, lines):
    for line in lines:
        log.write_line(line)
    log.close()


def test_the_processing_log_is_the_log_file_in_the_sessions_work_folder_and_the_import_log_sits_in_the_campaign(
        tmp_path):
    from app.child_log import IMPORT_LOG_NAME, LOG_NAME, import_log_path, processing_log_path
    assert processing_log_path(tmp_path / "S") == tmp_path / "S" / "work" / LOG_NAME
    assert import_log_path(tmp_path / "C") == tmp_path / "C" / IMPORT_LOG_NAME
    assert (LOG_NAME, IMPORT_LOG_NAME) == ("processing-log.txt", "import-log.txt")


@pytest.mark.parametrize("text, cut, expected", [
    pytest.param(f"token=hf_{TOKEN}", False, "token=hf_***", id="a-34-character-token"),
    pytest.param(f"hf_{BODY[:20]}", False, "hf_***", id="exactly-20-characters-is-masked"),
    pytest.param(f"hf_{BODY[:19]}", False, f"hf_{BODY[:19]}", id="19-characters-is-left-alone"),
    pytest.param("hf_hub_download", False, "hf_hub_download", id="a-library-name-is-left-alone"),
    pytest.param(f"a hf_{TOKEN} and hf_{BODY[3:37]} z", False, "a hf_*** and hf_*** z", id="two-tokens-on-a-line"),
    pytest.param(f"x hf_{TOKEN}_y", False, "x hf_***_y", id="an-underscore-ends-the-token"),
    pytest.param("abc hf_Ab3", True, "abc hf_***", id="a-cut-piece-masks-a-token-start"),
    pytest.param("abc hf_Ab3", False, "abc hf_Ab3", id="a-whole-line-keeps-a-short-hf-word"),
])
def test_mask_secrets_hides_a_hugging_face_token_of_twenty_or_more_characters(text, cut, expected):
    from app.child_log import mask_secrets
    assert mask_secrets(text, cut=cut) == expected


@pytest.mark.parametrize("ending", ["\n", ""], ids=["with-a-newline", "as-the-last-line-without-one"])
def test_a_line_of_exactly_the_maximum_length_is_yielded_whole(ending):
    from app.child_log import LINE_MAX_CHARS, stderr_lines
    line = ("0123456789" * LINE_MAX_CHARS)[:LINE_MAX_CHARS]
    assert list(stderr_lines(from_text(line + ending))) == [line]


def test_a_longer_line_is_cut_with_a_marker_and_the_rest_of_it_is_dropped_before_the_next_line():
    from app.child_log import LINE_MAX_CHARS, stderr_lines
    line = ("0123456789" * LINE_MAX_CHARS)[:LINE_MAX_CHARS + 1]
    assert list(stderr_lines(from_text(line + "\nnext\n"))) == [line[:LINE_MAX_CHARS] + " [cut]", "next"]


def test_a_token_cut_in_two_by_the_line_limit_is_masked_and_none_of_its_rest_is_logged():
    from app.child_log import LINE_MAX_CHARS, stderr_lines
    stem = "a" * (LINE_MAX_CHARS - 10)
    seen = list(stderr_lines(from_text(f"{stem}hf_{TOKEN}\nnext\n")))
    assert seen[0] == stem + "hf_***" + " [cut]"
    assert seen[1:] == ["next"]
    for start in range(len(TOKEN) - 3):
        assert TOKEN[start:start + 4] not in "\n".join(seen[1:])


def test_a_last_line_without_a_newline_is_yielded_and_an_empty_stream_yields_nothing():
    from app.child_log import stderr_lines
    assert list(stderr_lines(from_text("head\ntail"))) == ["head", "tail"]
    assert list(stderr_lines(from_text(""))) == []


def test_a_stream_that_fails_ends_the_lines_without_raising():
    from app.child_log import stderr_lines

    class Broken(io.TextIOBase):
        def readable(self):
            return True

        def read(self, size=-1):
            raise OSError("pipe broke")

        def readline(self, size=-1):
            raise ValueError("I/O operation on closed file")

    assert list(stderr_lines(Broken())) == []


def test_under_the_cap_the_file_holds_the_header_and_every_line_as_soon_as_it_is_written(tmp_path):
    from app.child_log import open_log
    path = tmp_path / "log.txt"
    log = open_log(path, HEADER)
    for line in ("one", "two", "three"):
        log.write_line(line)
    assert lines_of(path) == [HEADER, "one", "two", "three"]
    log.close()
    assert lines_of(path) == [HEADER, "one", "two", "three"]


def test_past_the_cap_the_file_keeps_the_head_a_count_of_what_was_left_out_and_the_latest_lines(tmp_path):
    from app.child_log import HEAD_BYTES, LOG_MAX_BYTES, open_log
    inputs = numbered_lines(3 * LOG_MAX_BYTES)
    path = tmp_path / "log.txt"

    write_all(open_log(path, HEADER), inputs)

    assert path.stat().st_size <= LOG_MAX_BYTES
    assert path.stat().st_size >= LOG_MAX_BYTES // 2
    kept = lines_of(path)
    assert kept[0] == HEADER
    marked = [i for i, line in enumerate(kept) if MARKER.match(line)]
    assert len(marked) == 1
    head, tail = kept[1:marked[0]], kept[marked[0] + 1:]
    assert head == inputs[:len(head)]
    assert tail == inputs[len(inputs) - len(tail):]
    assert tail[-1] == inputs[-1]
    assert int(MARKER.match(kept[marked[0]]).group(1)) == len(inputs) - len(head) - len(tail)
    fits_with_header = fits_in(inputs, HEAD_BYTES - len(HEADER) - 1)
    assert fits_with_header <= len(head) <= fits_in(inputs, HEAD_BYTES)


def fits_in(lines, limit):
    used = count = 0
    for line in lines:
        if used + len(line) + 1 > limit:
            break
        used += len(line) + 1
        count += 1
    return count


def test_the_file_never_passes_the_cap_even_when_the_marker_is_what_tips_it_over(tmp_path):
    from app.child_log import LOG_MAX_BYTES, open_log
    rng = random.Random(3)
    inputs = ["".join(rng.choices(string.ascii_lowercase, k=rng.randint(4, 9)))
              for _ in range(LOG_MAX_BYTES // 6)]
    path = tmp_path / "log.txt"

    write_all(open_log(path, HEADER), inputs)

    assert path.stat().st_size <= LOG_MAX_BYTES
    assert path.stat().st_size >= LOG_MAX_BYTES // 2
    assert lines_of(path)[-1] == inputs[-1]


def test_writing_more_lines_keeps_the_same_head_leaves_out_more_and_still_ends_with_the_last_line(tmp_path):
    from app.child_log import LOG_MAX_BYTES, open_log
    first = numbered_lines(3 * LOG_MAX_BYTES)
    more = numbered_lines(5 * LOG_MAX_BYTES)
    paths = [tmp_path / "first.txt", tmp_path / "more.txt"]

    write_all(open_log(paths[0], HEADER), first)
    write_all(open_log(paths[1], HEADER), more)

    results = []
    for path, inputs in zip(paths, (first, more)):
        kept = lines_of(path)
        marked = [i for i, line in enumerate(kept) if MARKER.match(line)]
        assert len(marked) == 1
        head, tail = kept[1:marked[0]], kept[marked[0] + 1:]
        assert tail[-1] == inputs[-1]
        assert tail == inputs[len(inputs) - len(tail):]
        assert path.stat().st_size <= LOG_MAX_BYTES
        results.append((head, int(MARKER.match(kept[marked[0]]).group(1))))
    assert results[0][0] == results[1][0]
    assert results[1][1] > results[0][1]


def test_the_file_is_rewritten_at_most_once_a_second_and_close_writes_the_final_state(tmp_path):
    from app.child_log import LOG_MAX_BYTES, REWRITE_S, open_log
    now = [0.0]
    path = tmp_path / "log.txt"
    log = open_log(path, HEADER, clock=lambda: now[0])
    filler = "f" * 1000
    written = 0
    while written < LOG_MAX_BYTES - 4000:
        log.write_line(filler)
        written += len(filler) + 1
    assert not any(MARKER.match(line) for line in lines_of(path))
    crossing = None
    for number in range(20):
        crossing = f"cross-{number}-" + "c" * 1000
        log.write_line(crossing)
        if any(MARKER.match(line) for line in lines_of(path)):
            break
    else:
        pytest.fail("the file never showed the left-out marker")
    assert lines_of(path)[-1] == crossing

    now[0] = 0.5 * REWRITE_S
    log.write_line("X-line")
    assert "X-line" not in path.read_bytes().decode("utf-8")

    now[0] = REWRITE_S
    log.write_line("Y-line")
    assert lines_of(path)[-2:] == ["X-line", "Y-line"]

    now[0] = 1.2 * REWRITE_S
    log.write_line("Z-line")
    log.close()
    assert lines_of(path)[-1] == "Z-line"


def test_a_symbolic_link_is_refused_and_what_it_points_at_is_left_alone(tmp_path):
    from app.child_log import open_log
    target = tmp_path / "target.txt"
    target.write_text("KEEP", encoding="utf-8")
    link = tmp_path / "log.txt"
    symlink_or_skip(link, target)

    assert open_log(link, HEADER) is None
    assert target.read_text(encoding="utf-8") == "KEEP"


def test_a_folder_at_the_path_or_a_missing_parent_folder_gives_no_log(tmp_path):
    from app.child_log import open_log
    (tmp_path / "log.txt").mkdir()
    assert open_log(tmp_path / "log.txt", HEADER) is None
    assert open_log(tmp_path / "missing" / "log.txt", HEADER) is None
    assert not (tmp_path / "missing").exists()


def test_a_new_log_replaces_the_old_one_instead_of_adding_to_it(tmp_path):
    from app.child_log import open_log
    path = tmp_path / "log.txt"
    path.write_text("OLD LINE 1\nOLD LINE 2\n" * 50, encoding="utf-8")

    log = open_log(path, HEADER)
    assert lines_of(path) == [HEADER]
    log.write_line("new")
    log.close()

    assert lines_of(path) == [HEADER, "new"]


def test_write_errors_never_reach_the_caller_even_past_the_cap_and_at_close(tmp_path):
    from app.child_log import LOG_MAX_BYTES, open_log
    calls = []

    class Flaky:
        def __init__(self, real):
            self.real = real

        def write(self, data):
            calls.append(1)
            if len(calls) >= 2:
                raise OSError("disk full")
            return self.real.write(data)

        def writelines(self, lines):
            for line in lines:
                self.write(line)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.real.close()

        def __getattr__(self, name):
            return getattr(self.real, name)

    def opener(*args, **kwargs):
        return Flaky(open(*args, **kwargs))

    log = open_log(tmp_path / "log.txt", HEADER, opener=opener)
    assert log is not None
    for _ in range(LOG_MAX_BYTES // 1000 + 10):
        log.write_line("w" * 1000)
    for _ in range(10):
        log.write_line("more")
    log.close()


@pytest.mark.parametrize("code, expected", [
    pytest.param(None, None, id="no-code"),
    pytest.param(1, "1", id="one"),
    pytest.param(255, "255", id="255-has-no-hex"),
    pytest.param(256, "256 (0x00000100)", id="256-has-padded-hex"),
    pytest.param(3221225477, "3221225477 (0xC0000005)", id="an-ntstatus-has-upper-case-hex"),
    pytest.param(-9, "-9", id="a-negative-code-has-no-hex"),
])
def test_exit_code_text_is_decimal_with_hex_only_above_255(code, expected):
    from app.child_log import exit_code_text
    assert exit_code_text(code) == expected


def helper_one(chain):
    if chain == "cause":
        raise ValueError("SENTINEL-A") from KeyError("SENTINEL-B")
    try:
        raise KeyError("SENTINEL-B")
    except KeyError:
        raise ValueError("SENTINEL-A")


@pytest.mark.parametrize("chain", ["cause", "context"])
def test_failure_lines_name_the_exception_types_and_frames_and_never_a_message(chain):
    from app.child_log import failure_lines
    try:
        helper_one(chain)
    except ValueError as caught:
        text = "\n".join(failure_lines(caught))
    assert "ValueError" in text and "KeyError" in text and "helper_one" in text
    assert "SENTINEL-A" not in text and "SENTINEL-B" not in text


def test_failure_lines_for_an_exception_with_no_chain_are_text_lines():
    from app.child_log import failure_lines
    try:
        helper_one("cause")
    except ValueError as caught:
        lines = failure_lines(caught)
    assert lines and all(isinstance(line, str) and "\n" not in line for line in lines)
    assert Path(__file__).name in "\n".join(lines)
