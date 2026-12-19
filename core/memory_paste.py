"""The paste-back format for campaign memory: the AI instructions, splitting a paste, parsing the block."""
import json

from core.memory_store import CampaignMemoryError

BEGIN_MARKER = "BEGIN CAMPAIGN MEMORY 1"
END_MARKER = "END CAMPAIGN MEMORY"

MEMORY_INSTRUCTIONS = """\
## Campaign memory update

Finally, add one more part for the app that keeps our campaign records. Put it in one code block: the line BEGIN CAMPAIGN MEMORY 1, then one JSON object, then the line END CAMPAIGN MEMORY.

Only include what is true and known in the game world. Leave out table talk: chit-chat, rules discussion, jokes and anything said out of character. If the table agreed something out of character that changes the campaign, such as a retcon or a house rule, include it as a fact with "in_game": false.

- "session_summary": one or two sentences about this session.
- "in_world_date": the in-game date if it was mentioned, otherwise "".
- "entities": every person, place, faction, item or plot thread that appeared or was mentioned. "name" is the best spelling. "kind" is person, place, faction, item or thread. "role" is pc or npc for a person. "aliases" lists other names and misspellings used for it. "status" is a few words, such as alive, dead or destroyed. "summary" is one or two sentences on who or what it is now. "alignment" is ally, neutral or enemy toward the party, for a person or faction only, and only when this session showed it.
- "facts": only things learned or changed this session. "about" is the entity's name. "text" is one sentence. "known_by" is "dm" if only the Dungeon Master knows it, "party" if the player characters know it, or a list of the names of the characters who know it. "contradicts" quotes the earlier note it contradicts, otherwise "".
- "links": how two entities are connected: "from" and "to" are entity names, "relation" is a few words such as "works for" or "is located in".
- "hooks": quests and loose ends the Dungeon Master could bring back later, such as a quest offered to the party or already under way, a promise, a threat or an unsolved mystery. "seed" is one sentence, "trigger" says what would bring it back, "status" is open (still afoot), paid_off (fulfilled) or dropped (abandoned), and "about" lists entity names.

Example:
BEGIN CAMPAIGN MEMORY 1
{"session_summary": "The party reached Thornwick and met Lord Vael.", "in_world_date": "", "entities": [{"name": "Lord Vael", "kind": "person", "role": "npc", "aliases": ["the Baron"], "status": "alive", "summary": "Ruler of Thornwick who distrusts outsiders.", "alignment": "neutral"}, {"name": "Thornwick", "kind": "place", "aliases": [], "status": "", "summary": "A walled river town."}], "facts": [{"about": "the Baron", "text": "Lord Vael banned weapons inside the town walls.", "known_by": "party", "in_game": true, "contradicts": ""}], "links": [{"from": "Lord Vael", "to": "Thornwick", "relation": "rules"}], "hooks": [{"seed": "Lord Vael hides something under the old mill.", "trigger": "When the party next visits the mill.", "status": "open", "about": ["Lord Vael"]}]}
END CAMPAIGN MEMORY"""

_SECTIONS = ("entities", "facts", "links", "hooks")
_TEXTS = ("session_summary", "in_world_date")


def _marker(line):
    return line.strip().strip("`").strip().casefold()


def _is_fence(line):
    return line.strip().startswith("```")


def split_paste(raw):
    """(notes_text, block_text) from a paste; block_text is None when the paste has no memory part."""
    lines = raw.split("\n")
    begins = [i for i, line in enumerate(lines) if _marker(line).startswith("begin campaign memory")]
    if not begins:
        return raw.strip(), None
    begin = begins[0]
    ends = [i for i in range(begin + 1, len(lines)) if _marker(lines[i]) == END_MARKER.casefold()]
    if len(begins) > 1 or _marker(lines[begin]) != BEGIN_MARKER.casefold() or not ends:
        raise CampaignMemoryError("memory_block_unreadable")
    end = ends[0]
    block = [line for line in lines[begin + 1:end] if not _is_fence(line)]
    drop = {begin - 1 if begin and _is_fence(lines[begin - 1]) else None,
            end + 1 if end + 1 < len(lines) and _is_fence(lines[end + 1]) else None}
    notes = [line for i, line in enumerate(lines) if not begin <= i <= end and i not in drop]
    return "\n".join(notes).strip(), "\n".join(block)


def notes_part(raw):
    """The campaign-notes text of a paste: what split_paste returns, or, when the block can't be delimited, the lines before it."""
    try:
        return split_paste(raw)[0]
    except CampaignMemoryError:
        lines = raw.split("\n")
        begin = next(i for i, line in enumerate(lines) if _marker(line).startswith("begin campaign memory"))
        if begin and _is_fence(lines[begin - 1]):
            begin -= 1
        return "\n".join(lines[:begin]).strip()


def _no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def parse_block(block_text):
    """The memory object from a block's text, with every section present; records aren't checked."""
    try:
        data = json.loads(block_text, object_pairs_hook=_no_duplicate_keys)
        json.dumps(data, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError) as e:
        raise CampaignMemoryError("memory_block_unreadable") from e
    if not isinstance(data, dict):
        raise CampaignMemoryError("memory_block_unreadable")
    out = {}
    for key in _TEXTS:
        out[key] = data.get(key, "")
        if not isinstance(out[key], str):
            raise CampaignMemoryError("memory_block_unreadable")
    for key in _SECTIONS:
        out[key] = data.get(key, [])
        if not isinstance(out[key], list):
            raise CampaignMemoryError("memory_block_unreadable")
    return out
