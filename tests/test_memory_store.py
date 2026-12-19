import pytest
from memory_fakes import S, S2, assert_memory_error, make_camp
from processing_fakes import snapshot

PERSON_ID = "person-lord-vael"
PERSON_TEXT = '''id = "person-lord-vael"
kind = "person"
name = "Lord Vael"
aliases = ["the Baron", "Zoë's uncle"]
role = "npc"
player = ""
voice = ""
first_seen = "2026-12-01_1900"
status = "alive"
summary = "Rules \\"the march\\"."

[[alignment]]
value = "neutral"
session = "2026-12-01_1900"

[[alignment]]
value = "enemy"
session = "2026-12-08_1900"

[[fact]]
id = "2026-12-01_1900-f1"
text = "He owes Thorin 50 gold."
session = "2026-12-01_1900"
in_game = true
known_by = "characters"
characters = ["person-thorin"]
contradicts = ""

[[link]]
to = "place-thornwick"
relation = "rules"
session = "2026-12-01_1900"
'''
PLACE_TEXT = '''id = "place-thornwick"
kind = "place"
name = "Thornwick"
aliases = []
first_seen = "2026-12-01_1900"
status = ""
summary = "A walled river town."
'''
MINIMAL_PLACE = 'id = "place-x"\nkind = "place"\nname = "X"\n'
MINIMAL_PLACE_CANON = ('id = "place-x"\nkind = "place"\nname = "X"\naliases = []\nfirst_seen = ""\n'
                       'status = ""\nsummary = ""\n')
PERSON_DEFAULTS = ('id = "person-x"\nkind = "person"\nname = "X"\n\n[[fact]]\nid = "f1"\n'
                   f'text = "t"\nsession = "{S}"\n')
PERSON_DEFAULTS_CANON = ('id = "person-x"\nkind = "person"\nname = "X"\naliases = []\nrole = "npc"\n'
                         'player = ""\nvoice = ""\nfirst_seen = ""\nstatus = ""\nsummary = ""\n\n'
                         f'[[fact]]\nid = "f1"\ntext = "t"\nsession = "{S}"\nin_game = true\n'
                         'known_by = "dm"\ncharacters = []\ncontradicts = ""\n')
ALIGN = f'\n[[alignment]]\nvalue = "ally"\nsession = "{S}"\n'
FACT = f'\n[[fact]]\nid = "f1"\ntext = "t"\nsession = "{S}"\n'
LINK = f'\n[[link]]\nto = "place-y"\nrelation = "rules"\nsession = "{S}"\n'
HOOK = ('\n[[hook]]\nid = "hook-a"\nseed = "s"\ntrigger = ""\nstatus = "open"\nabout = []\n'
        f'session = "{S}"\nupdated = "{S}"\n')


@pytest.fixture
def camp(tmp_path):
    return make_camp(tmp_path)


def minimal(entity_id="place-x", kind="place", extra=""):
    return f'id = "{entity_id}"\nkind = "{kind}"\nname = "X"\n{extra}'


def put(camp, rel, content):
    path = camp.dir / "memory" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if content is None:
        path.mkdir()
    else:
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def test_loading_a_campaign_with_no_memory_folder_gives_an_empty_store_and_creates_nothing(camp):
    from core.memory_store import load_store
    before = snapshot(camp.root)
    store = load_store(camp.dir)
    assert store.entities == {}
    assert store.hooks == ()
    assert set(store.saved_sessions) == set()
    assert snapshot(camp.root) == before
    assert not (camp.dir / "memory").exists()


@pytest.mark.parametrize("entity_id, text", [
    pytest.param(PERSON_ID, PERSON_TEXT, id="a-person-with-alignment-fact-and-link"),
    pytest.param("place-thornwick", PLACE_TEXT, id="b-place-has-no-person-keys-and-no-tables"),
])
def test_entity_toml_writes_the_documented_text_and_the_file_loads_back_equal(tmp_path, entity_id, text):
    from core.memory_store import entity_toml, load_store
    first = make_camp(tmp_path / "one")
    put(first, f"entities/{entity_id}.toml", text)
    entity = load_store(first.dir).entities[entity_id]
    written = entity_toml(entity)
    assert written == text
    second = make_camp(tmp_path / "two")
    put(second, f"entities/{entity_id}.toml", written)
    assert load_store(second.dir).entities == {entity_id: entity}


def test_toml_string_escapes_backslash_quote_and_control_characters_and_keeps_other_text():
    from core.campaign import toml_string
    assert toml_string('a"b\\c\nZoë\x7f') == '"a\\"b\\\\c\\u000AZoë\\u007F"'


def memory_is_a_file(camp):
    (camp.dir / "memory").write_text("a file where the folder should be", encoding="utf-8")
    return camp.dir / "memory"


BAD_FILES = [
    pytest.param(lambda c: put(c, "entities/place-x.toml", "["), id="toml-syntax"),
    pytest.param(lambda c: put(c, "entities/place-x.toml", b"\xff"), id="not-utf8"),
    pytest.param(lambda c: put(c, "entities/place-x.toml", minimal("place-y")), id="id-differs-from-stem"),
    pytest.param(lambda c: put(c, "entities/place-x.toml", minimal("place-x", "person")),
                 id="id-prefix-differs-from-kind"),
    pytest.param(lambda c: put(c, "entities/place-x.toml", minimal(kind="dragon")), id="kind-unknown"),
    pytest.param(lambda c: put(c, "entities/place-x.toml", minimal(extra='colour = "red"\n')),
                 id="unknown-key"),
    pytest.param(lambda c: put(c, "entities/place-x.toml", minimal(extra='role = "npc"\n')),
                 id="role-on-a-place"),
    pytest.param(lambda c: put(c, "entities/item-x.toml", minimal("item-x", "item", ALIGN)),
                 id="alignment-on-an-item"),
    pytest.param(lambda c: put(c, "entities/person-x.toml",
                               minimal("person-x", "person", ALIGN.replace("ally", "friendly"))),
                 id="alignment-value-friendly"),
    pytest.param(lambda c: put(c, "entities/person-x.toml", minimal("person-x", "person", FACT
                               + 'known_by = "characters"\ncharacters = []\n')),
                 id="characters-known-by-with-an-empty-list"),
    pytest.param(lambda c: put(c, "entities/person-x.toml", minimal("person-x", "person", FACT
                               + 'known_by = "party"\ncharacters = ["person-x"]\n')),
                 id="party-known-by-with-characters"),
    pytest.param(lambda c: put(c, "entities/person-x.toml", minimal("person-x", "person", FACT + FACT)),
                 id="two-facts-with-one-id"),
    pytest.param(lambda c: put(c, "entities/person-x.toml", minimal("person-x", "person", FACT
                               + 'in_game = "yes"\n')),
                 id="in-game-is-not-a-boolean"),
    pytest.param(lambda c: put(c, "entities", "a file where the folder should be"),
                 id="entities-is-a-file"),
    pytest.param(memory_is_a_file, id="memory-is-a-file"),
    pytest.param(lambda c: put(c, "hooks.toml", HOOK.replace('"open"', '"done"')), id="hook-status-done"),
    pytest.param(lambda c: put(c, "hooks.toml", HOOK + HOOK), id="hooks-with-one-id-twice"),
]


@pytest.mark.parametrize("make_bad", BAD_FILES)
def test_an_unusable_memory_file_refuses_the_load_naming_that_file(camp, make_bad):
    from core.memory_store import load_store
    bad = make_bad(camp)
    with pytest.raises(ValueError) as caught:
        load_store(camp.dir)
    assert_memory_error(caught, "memory_file_unusable", bad)


@pytest.mark.parametrize("files, expected, sessions", [
    pytest.param({"entities/place-x.toml": b"\xef\xbb\xbf" + MINIMAL_PLACE.encode()},
                 {"place-x": MINIMAL_PLACE_CANON}, set(), id="a-bom-prefixed-file"),
    pytest.param({"entities/place-x.toml": MINIMAL_PLACE}, {"place-x": MINIMAL_PLACE_CANON}, set(),
                 id="b-only-id-kind-and-name-take-defaults"),
    pytest.param({"entities/person-x.toml": PERSON_DEFAULTS}, {"person-x": PERSON_DEFAULTS_CANON}, set(),
                 id="c-person-and-fact-defaults"),
    pytest.param({"entities/place-x.toml": MINIMAL_PLACE, "entities/place-x.toml.tmp": "[",
                  "entities/notes.txt": "[", "entities/y.toml": None},
                 {"place-x": MINIMAL_PLACE_CANON}, set(), id="d-tmp-other-files-and-folders-are-ignored"),
    pytest.param({"entities/person-x.toml": minimal("person-x", "person", ALIGN + FACT + LINK)},
                 None, set(), id="e-every-table-kind-loads"),
    pytest.param({f"log/{S}.toml": "not toml ["}, {}, {S}, id="f-log-entries-count-by-file-stem-only"),
])
def test_accepted_memory_files_load_with_their_defaults_and_ignore_stray_files(camp, files, expected,
                                                                                sessions):
    from core.memory_store import entity_toml, load_store
    for rel, content in files.items():
        put(camp, rel, content)
    store = load_store(camp.dir)
    if expected is None:
        assert sorted(store.entities) == ["person-x"]
    else:
        assert {i: entity_toml(e) for i, e in store.entities.items()} == expected
    assert set(store.saved_sessions) == sessions


@pytest.mark.parametrize("prefix, text, taken, expected", [
    pytest.param("person", "Lord Vael", set(), "person-lord-vael", id="plain"),
    pytest.param("person", "Zoë the Bard", set(), "person-zoe-the-bard", id="ascii-fold"),
    pytest.param("person", "!!!", set(), "person-unnamed", id="punctuation-only"),
    pytest.param("person", "鈴木", set(), "person-unnamed", id="no-ascii-left"),
    pytest.param("person", "Lord Vael", {"person-lord-vael"}, "person-lord-vael-2", id="first-collision"),
    pytest.param("person", "Lord Vael", {"person-lord-vael", "person-lord-vael-2"},
                 "person-lord-vael-3", id="second-collision"),
    pytest.param("place", "abcdefg " * 10, set(), "place-" + "-".join(["abcdefg"] * 6),
                 id="long-name-is-cut-and-the-trailing-dash-trimmed"),
])
def test_make_id_slugs_the_text_and_numbers_a_collision(prefix, text, taken, expected):
    from core.memory_store import make_id
    assert make_id(prefix, text, taken) == expected


def test_current_alignment_is_the_entry_in_force_at_a_session_not_the_last_one_listed(camp):
    from core.memory_store import current_alignment, load_store
    two = ALIGN.replace(S, S2).replace("ally", "enemy") + ALIGN.replace("ally", "neutral")
    put(camp, "entities/person-a.toml", minimal("person-a", "person", two))
    put(camp, "entities/person-b.toml", minimal("person-b", "person"))
    entities = load_store(camp.dir).entities
    a, b = entities["person-a"], entities["person-b"]
    assert current_alignment(a) == "enemy"
    assert current_alignment(a, "2026-12-05_1900") == "neutral"
    assert current_alignment(a, S2) == "enemy"
    assert current_alignment(a, "2026-11-01_0000") is None
    assert current_alignment(b) is None
