"""What the AI is shown of backgrounds and hand-written facts, in the selection and on all three routes."""
import pytest
from ai_pass_helpers import HEAD_MEMORY, FakeComplete, make_env, run_pass, section, session_rows
from handoff_fakes import HandoffRig
from memory_select_fakes import ENTITY_HEADING, S1, S2, S3, S4, ent, fct, store, write_store
from process_job_fakes import GTX1060, Job

HEADING = "### Player character backgrounds"
INTRO = ("(Written by the group about the time before or outside the recordings. Use it to understand the "
         "session. It is already known: don't report it as new, and keep it out of anything meant for the "
         "players unless this session revealed it.)")


def select(entities, transcript="", notes="", **limits):
    from core.memory_select import select_memory
    return select_memory(store(entities), transcript, notes, **limits)


def background_texts(lines):
    """`{name: text}` from the background part's lines."""
    start = lines.index(HEADING) + 3
    found = {}
    for line in lines[start:]:
        if not line.startswith("- **"):
            break
        name = line.split("**")[1]
        found[name] = line.split("): ", 1)[1]
    return found


def test_every_background_comes_first_whether_or_not_the_character_is_mentioned():
    entities = [
        ent("person-thorin", "Thorin", role="pc", player="Dave",
            background="Left the army.\n\nNever speaks of it."),
        ent("person-randy", "Randy", role="pc", player="Nolan", background="Grew up at sea."),
        ent("person-bram", "Bram", background="Runs the mill."),
        ent("person-zoe", "Zoë", role="pc", player="Ann"),
        ent("place-thornwick", "Thornwick"),
    ]

    text = select(entities, "We reach Thornwick.")

    assert text == "\n".join([
        HEADING,
        "",
        INTRO,
        "- **Bram** (person, NPC): Runs the mill.",
        "- **Randy** (person, PC played by Nolan): Grew up at sea.",
        "- **Thorin** (person, PC played by Dave): Left the army. Never speaks of it.",
        "",
        "### Mentioned in this session",
        "",
        "- **Thornwick** (place)",
    ])


def test_over_budget_only_the_longest_backgrounds_are_cut_and_nobody_is_left_out():
    entities = [ent("person-aki", "Aki", background="a" * 2000),
                ent("person-bo", "Bo", background="b" * 100),
                ent("person-cy", "Cy", background="c" * 400)]

    texts = background_texts(select(entities, background_budget=1000).splitlines())

    assert (texts["Bo"], texts["Cy"]) == ("b" * 100, "c" * 400)
    assert texts["Aki"].endswith("…")
    assert 490 <= len(texts["Aki"]) <= 500
    assert sum(map(len, texts.values())) <= 1000


def fact_texts_shown(text):
    return [(line.split("): ", 1)[1], "written by hand)" in line)
            for line in text.splitlines() if line.startswith("  - Fact")]


@pytest.mark.parametrize("fact_limit, expected", [
    pytest.param(2, [("Hand three.", True), ("Hand four.", True), ("Hand five.", True), ("Hand six.", True),
                     ("Hand seven.", True), ("Session three.", False), ("Session four.", False)], id="two"),
    pytest.param(0, [], id="none"),
])
def test_the_latest_five_hand_written_facts_are_shown_first_on_top_of_the_latest_noted_ones(
        fact_limit, expected):
    def hand(number, word, session=""):
        return fct(f"hand-{number}", f"Hand {word}.", session, by_hand=True)

    facts = (hand(1, "one"), fct("b", "Session two.", S2), hand(2, "two"), fct("d", "Session four.", S4),
             hand(3, "three"), fct("a", "Session one.", S1), hand(4, "four", S3), hand(5, "five"),
             fct("c", "Session three.", S3), hand(6, "six"), hand(7, "seven"))

    text = select([ent("person-randy", "Randy", facts=facts)], "Randy", fact_limit=fact_limit)

    assert "- **Randy** (person, NPC)" in text.splitlines()
    assert fact_texts_shown(text) == expected


def test_a_long_entry_drops_its_oldest_hand_written_facts_instead_of_emptying_the_mentioned_part():
    def long(start):
        return f"{start} {'x' * 300}"[:300]

    facts = (fct("a", long("Noted one."), S1), fct("b", long("Noted two."), S2),
             *(fct(f"hand-{n}", long(f"Hand {n}."), "", by_hand=True) for n in range(1, 6)))
    entities = [ent("person-randy", "Randy", status=long("Alive."), summary=long("Sailor."), facts=facts),
                ent("person-bram", "Bram"), ent("place-mill", "Mill")]

    text = select(entities, "Randy and Randy meet Bram at the Mill.", fact_limit=2, entity_budget=3000,
                  hand_fact_budget=1500)

    lines = text.splitlines()
    assert "- **Randy** (person, NPC)" in lines
    assert [line.split("): ", 1)[1][:7] for line in lines if "written by hand)" in line] == [
        "Hand 2.", "Hand 3.", "Hand 4.", "Hand 5."]
    for start in ("  - Status: Alive.", "  - Summary: Sailor."):
        assert any(line.startswith(start) for line in lines)
    assert sum(": Noted " in line for line in lines) == 2
    assert "- **Bram** (person, NPC)" in lines and "- **Mill** (place)" in lines
    assert len("\n".join(lines[lines.index("### Mentioned in this session") + 2:])) <= 3000


PLAYED_BY = {"Ra": "Anthony", "Randy": "Nolan", "Aurora": "Brittany", "Thorin": "Kim"}
ONLOOKERS = ("Bram", "Cora", "Dunn", "Edda")


def padded(start, length):
    return f"{start} {'x' * length}"[:length]


def mentioned_part_of_an_ai_notes_prompt(root, hand_count):
    env = make_env(root, [{"start": 10 * i, "end": 10 * i + 8, "speaker": list(PLAYED_BY)[i % 4],
                           "text": "Bram, Cora, Dunn and Edda wait." if i == 0
                           else "Ra, Randy, Aurora and Thorin ride on."} for i in range(12)])

    def basic(name, **fields):
        return ent(f"person-{name.lower()}", name, status=padded(f"{name} status.", 300),
                   summary=padded(f"{name} summary.", 300), **fields)

    pcs = [basic(name, role="pc", player=player,
                 facts=tuple(fct(f"hand-{n}", padded(f"{name} hand {n}.", 150), "", by_hand=True)
                             for n in range(1, hand_count + 1)))
           for name, player in PLAYED_BY.items()]
    write_store(env.campaign, [*pcs, *(basic(name) for name in ONLOOKERS)])
    fake = FakeComplete()
    run_pass(env, fake, party={**{player: name for name, player in PLAYED_BY.items()}, "Jordan": "DM"})

    assert fake.indices == [1]
    lines = section(fake.user(1), HEAD_MEMORY)
    return [line for line in lines[lines.index(ENTITY_HEADING):] if line]


def test_hand_written_facts_in_ai_notes_have_their_own_budget_and_never_push_an_entry_out(tmp_path):
    parts = {n: mentioned_part_of_an_ai_notes_prompt(tmp_path / str(n), n) for n in (0, 1, 2, 3, 5)}

    without_any = parts[0]
    assert sorted(line.split("**")[1] for line in without_any if line.startswith("- **")) == sorted(PLAYED_BY)
    assert without_any[-1] == "- (Left out to keep this short: 4 more.)"

    for count, part in parts.items():
        hand = [line for line in part if "written by hand)" in line]
        assert [line for line in part if "written by hand)" not in line] == without_any, count
        for name in PLAYED_BY if count else ():
            assert any(f"{name} hand {count}." in line for line in hand), (count, name)
        cost = sum(len(line) + 1 for line in hand)
        assert cost <= 2000, count
        if count <= 2:
            assert len(hand) == 4 * count
        else:
            assert 2000 - cost < len(hand[0]) + 1, count


def hand_facts_by_entry(text):
    found = {}
    for line in text.splitlines():
        if line.startswith("- **"):
            shown = found.setdefault(line.split("**")[1], [])
        elif "written by hand)" in line:
            shown.append(line.split("): ", 1)[1])
    return found


def ranked_hand_entries(xan_latest="Xan fact 5."):
    def entry(name, count, latest=None):
        facts = tuple(fct(f"hand-{n}", latest if latest and n == count else f"{name} fact {n}.", "",
                          by_hand=True) for n in range(1, count + 1))
        return ent(f"person-{name.lower()}", name, facts=facts)

    return [entry("Xan", 5, xan_latest), entry("Yew", 5), entry("Zed", 1), entry("Wim", 1)]


RANKING = "Xan Xan Xan Xan Yew Yew Yew Zed Zed Wim"
ALL_BUT_WIM = sum(len(f"- **{name}** (person, NPC)") + 1 for name in ("Xan", "Yew", "Zed"))


def hand_line(entities, fact_text):
    (line,) = [line for line in select(entities, RANKING).splitlines() if line.endswith(f"): {fact_text}")]
    return line


def every_shown_entry_in_turn_gets_its_latest_then_its_second_latest():
    entities = ranked_hand_entries()
    cost = len(hand_line(entities, "Xan fact 5.")) + 1

    for budget, xan in ((4 * cost, ["Xan fact 4.", "Xan fact 5."]), (4 * cost - 1, ["Xan fact 5."])):
        text = select(entities, RANKING, entity_budget=ALL_BUT_WIM, hand_fact_budget=budget)

        assert hand_facts_by_entry(text) == {"Xan": xan, "Yew": ["Yew fact 5."], "Zed": ["Zed fact 1."]}
        assert "- (Left out to keep this short: 1 more.)" in text.splitlines()


def a_fact_that_does_not_fit_ends_only_that_entrys_turn():
    long_text = padded("Xan long.", 300)
    entities = ranked_hand_entries(xan_latest=long_text)
    budget = len(hand_line(entities, long_text))
    assert 6 * (len(hand_line(entities, "Xan fact 4.")) + 1) <= budget

    text = select(entities, RANKING, entity_budget=ALL_BUT_WIM, hand_fact_budget=budget)

    assert hand_facts_by_entry(text) == {"Xan": [], "Yew": [f"Yew fact {n}." for n in range(1, 6)],
                                         "Zed": ["Zed fact 1."]}


@pytest.mark.parametrize("case", [every_shown_entry_in_turn_gets_its_latest_then_its_second_latest,
                                  a_fact_that_does_not_fit_ends_only_that_entrys_turn])
def test_the_budget_for_hand_written_facts_is_shared_round_by_round_among_the_entries_shown(case):
    case()


def long_background(letter):
    return letter * 2000


def cast():
    ra = ent("person-ra", "Ra", role="pc", player="Anthony", background=long_background("r"))
    others = [ent(f"person-{name.lower()}", name, background=long_background(name[0].lower()))
              for name in ("Bram", "Cora", "Dunn", "Edda")]
    return [ra, *others]


WHOLE_RA = "- **Ra** (person, PC played by Anthony): " + long_background("r")


def copied_hand_off(tmp_path):
    rig = HandoffRig(tmp_path)
    write_store(rig.campaign, cast())
    rig.vm().copy()
    (text,) = rig.copied
    assert WHOLE_RA in text.splitlines()


def processed_hand_off(tmp_path):
    job = Job(tmp_path, gpu=GTX1060)
    try:
        write_store(job.campaign, cast())
        assert job.run() == 0
        assert WHOLE_RA in job.rig.text("for_ai.md").splitlines()
    finally:
        job.close()


def every_part_of_ai_notes(tmp_path):
    env = make_env(tmp_path, [{**row, "speaker": "Jordan"} for row in session_rows()])
    write_store(env.campaign, cast())
    fake = FakeComplete()
    run_pass(env, fake)

    assert fake.indices == [1, 2, 3]
    for call in fake.calls:
        texts = background_texts(section(call.user, HEAD_MEMORY))
        assert sorted(texts) == ["Bram", "Cora", "Dunn", "Edda", "Ra"]
        assert texts["Ra"].startswith("r" * 100)
        assert sum(map(len, texts.values())) <= 3000


@pytest.mark.parametrize("route", [copied_hand_off, processed_hand_off, every_part_of_ai_notes])
def test_a_background_reaches_the_ai_for_a_session_that_never_names_the_character(tmp_path, route):
    route(tmp_path)
