import pytest
from qt_fakes import FONT_FORMS, body_font, qt_application

pytest.importorskip("PySide6")

WIDTHS = (*range(220, 301), 120, 400)
SUFFIXES = ("", " — ally", " — neutral", " — enemy")
WORD_LENGTHS = (5, 3, 9, 14, 2, 7, 1, 11, 6, 4, 8, 10, 12, 13)
LETTERS = "MordanthWielGcvpuBkyJ"
LONG_FLAME = "The Order of the Silver Flame (faction) — neutral"
FACT_ROW = ("Brann owes the Guild a considerable debt from the winter the caravan was lost in the pass, and he "
            "has been paying it back in favours, in maps of the old roads and in the names of the families "
            "who sold him out. Cato is totally loyal.")
NO_SPACE_NAME = "A" + "a" * 59
TOLERANCE = 1


@pytest.fixture(scope="module")
def qt_app():
    return qt_application()


def make_name(length):
    words, used, i = [], 0, 0
    while used < length:
        size = WORD_LENGTHS[(i + length) % len(WORD_LENGTHS)]
        words.append("".join(LETTERS[(i * 7 + j * 3 + length) % len(LETTERS)] for j in range(size)).capitalize())
        used += size + 1
        i += 1
    return " ".join(words)[:length].rstrip()


def texts_under_test():
    names = {n: None for n in (make_name(length) for length in range(1, 71)) if n}
    rows = [name + suffix for name in names for suffix in SUFFIXES]
    return [*rows, LONG_FLAME, FACT_ROW]


def wrap_problems(wrap_row, font, text, width):
    from PySide6.QtGui import QFontMetricsF
    metrics = QFontMetricsF(font)

    def advance(piece):
        return metrics.horizontalAdvance(piece)

    lines = wrap_row(text, font, width)
    problems = []
    position = 0
    for i, line in enumerate(lines):
        if not line:
            problems.append("empty line")
        if advance(line) > width + TOLERANCE:
            problems.append(f"line {line!r} is {advance(line):.1f} px wide")
        if text[position:position + len(line)] != line:
            problems.append(f"lines do not tile the text at {line!r}")
            return problems
        position += len(line)
        if i == len(lines) - 1:
            break
        if text[position:position + 1] == " ":
            position += 1
            next_word = text[position:].split(" ")[0]
            if advance(next_word) <= width - TOLERANCE and advance(f"{line} {next_word}") <= width - 2 * TOLERANCE:
                problems.append(f"broke before {next_word!r} although it fits on {line!r}")
        else:
            start = text.rfind(" ", 0, position) + 1
            end = text.find(" ", position)
            word = text[start:len(text) if end == -1 else end]
            if advance(word) <= width - TOLERANCE:
                problems.append(f"split {word!r}, which fits the line")
    if position != len(text):
        problems.append("text left over after the last line")
    if "…" in "".join(lines):
        problems.append("an ellipsis was added")
    last_word = text.split(" ")[-1]
    if advance(last_word) <= width and not lines[-1].endswith(last_word):
        problems.append(f"last line {lines[-1]!r} does not end in {last_word!r}")
    return problems


@pytest.mark.parametrize("form", FONT_FORMS)
def test_wrap_row_keeps_every_line_within_the_width_and_ends_on_the_rows_last_word_at_every_width_and_name_length(
        qt_app, form):
    from app.encyclopedia_delegate import wrap_row
    font = body_font(form)
    failures = []
    for width in WIDTHS:
        for text in texts_under_test():
            failures += [f"{form} width {width} {text!r}: {p}" for p in wrap_problems(wrap_row, font, text, width)]
    assert not failures, f"{len(failures)} problems, first: {failures[:4]}"


@pytest.mark.parametrize("text, width, last_word", [
    (NO_SPACE_NAME + " — enemy", 254, "enemy"),
    (NO_SPACE_NAME + " — enemy", 120, "enemy"),
    (NO_SPACE_NAME, 254, None),
], ids=["with-word-254", "with-word-120", "bare-254"])
def test_wrap_row_breaks_a_name_with_no_spaces_inside_the_word_and_keeps_the_trailing_word(
        qt_app, text, width, last_word):
    from PySide6.QtGui import QFontMetricsF

    from app.encyclopedia_delegate import wrap_row
    font = body_font()
    lines = wrap_row(text, font, width)
    metrics = QFontMetricsF(font)
    assert len(lines) >= 2
    assert lines[0] != text.split(" ")[0]
    assert all(metrics.horizontalAdvance(line) <= width + TOLERANCE for line in lines)
    assert "".join(lines).replace(" ", "") == text.replace(" ", "")
    if last_word:
        assert lines[-1].endswith(last_word)


def test_wrap_row_returns_one_empty_line_for_empty_text_and_one_glyph_per_line_when_the_width_is_below_a_glyph(
        qt_app):
    from app.encyclopedia_delegate import wrap_row
    font = body_font()
    assert wrap_row("", font, 254) == ("",)
    assert wrap_row("abc", font, 1) == ("a", "b", "c")
