"""Ask answer cards: turn the model's tagged reply into a one-line answer plus one short line
per site, and pick the facts a card may show.

The model replies in lines like
    ANSWER: one sentence answering the question [1]
    RMP: what RateMyProfessor reviews say [1][2]
    REDDIT: what Reddit comments say [3]
with "E1 RMP:", "E2 REDDIT:" … when several professors or courses are compared. Everything
here is pure (no I/O), so chat_answer and chat_question can share it and tests need no model.
"""
import re

_ON = {"true", "1", "yes", "on"}

# Optional bullet/markdown before the tag, an optional entity number, the tag, then the colon
# with any bold markers around it: "**ANSWER:** a", "- **rmp:** b", "• E2 Reddit: c".
_TAG = re.compile(r"^[\s\-*•·>]*(?:E(\d+)\s+)?(ANSWER|RMP|REDDIT)[\s*]*:[\s*]*", re.I)
# A tag the format doesn't use ("NOTE:", "SUMMARY:"): its line is dropped, not glued onto the
# line above.
_OTHER_TAG = re.compile(r"^[\s\-*•·>]*[A-Z][A-Z0-9 ]{1,15}[\s*]*:")
_CITE = re.compile(r"\[(\d+)\]")

SOURCE_LABEL = {"rmp": "RateMyProfessor", "reddit": "Reddit"}

PROFESSOR_COURSES_MAX = 6
RECENT_PROFESSORS_MAX = 4


def cards_enabled(raw):
    """The ASK_ANSWER_CARDS switch. Unset means on; anything that isn't clearly on (a typo
    during an incident, say) means off, which falls back to the old paragraph answers."""
    value = (raw if raw is not None else "true").strip().lower()
    return value in _ON


def _squash(text):
    return " ".join((text or "").split())


def parse_reply(text, n_entities):
    """{"summary", "lines": [{"entity" (0-based), "source", "text"}]} from a tagged reply, or
    None when it has no ANSWER line (the caller then shows the reply as a paragraph)."""
    summary = None
    order = []          # (entity, source) keys in the order first seen
    texts = {}          # key -> list of text pieces
    current = None      # "summary", a key, or None when the last line was dropped
    for raw_line in (text or "").splitlines():
        if not raw_line.strip():
            continue
        m = _TAG.match(raw_line)
        if not m:
            if _OTHER_TAG.match(raw_line):
                current = None
            elif current == "summary":
                summary.append(raw_line)
            elif current is not None:
                texts[current].append(raw_line)
            continue
        num, tag, rest = m.group(1), m.group(2).upper(), raw_line[m.end():]
        if tag == "ANSWER":
            if summary is None:
                summary = [rest]
                current = "summary"
            else:
                current = None          # a second ANSWER line is ignored
            continue
        if n_entities > 1:
            entity = int(num) - 1 if num else -1
        else:
            entity = 0 if num in (None, "1") else -1
        if not 0 <= entity < max(n_entities, 1):
            current = None
            continue
        key = (entity, tag.lower())
        if key not in texts:
            order.append(key)
            texts[key] = []
        texts[key].append(rest)
        current = key
    if summary is None:
        return None
    lines = [{"entity": e, "source": s, "text": _squash(" ".join(texts[(e, s)]))} for e, s in order]
    return {"summary": _squash(" ".join(summary)), "lines": [l for l in lines if l["text"]]}


def drop_mismatched(lines, source_of, entity_of):
    """Only the lines whose every [N] is a quote from that line's own site and entity. A line
    with no citation is dropped too: a site line is a summary of quotes, so it needs one."""
    kept = []
    for line in lines:
        nums = [int(n) for n in _CITE.findall(line["text"])]
        if nums and all(1 <= n <= len(source_of)
                        and source_of[n - 1] == line["source"]
                        and entity_of[n - 1] == line["entity"] for n in nums):
            kept.append(line)
    return kept


def flat_answer(summary, lines, names):
    """The answer as one string: what validation, the conduct check, ask_log and older clients
    see. A card shows nothing that isn't in it."""
    parts = [summary.strip()]
    for line in lines:
        text = line["text"].strip()
        if not text.endswith((".", "!", "?")):
            text += "."
        label = SOURCE_LABEL[line["source"]]
        if len(names) > 1:
            parts.append(f"{names[line['entity']]}, on {label}: {text}")
        else:
            parts.append(f"On {label}: {text}")
    return " ".join(p for p in parts if p)


def strip_tags(text):
    """A reply that didn't parse, as one paragraph: tags removed, lines joined."""
    pieces = [_TAG.sub("", line, count=1) for line in (text or "").splitlines()]
    return _squash(" ".join(pieces))


def card_facts(facts, professor_slug, course_code):
    """The facts a card shows, and nothing else from retrieval."""
    facts = facts or {}
    base = {
        "kind": "course" if facts.get("kind") == "course" else "professor",
        "name": facts.get("name"),
        "department": facts.get("department"),
        "professor_slug": professor_slug,
        "course_code": course_code,
    }
    if base["kind"] == "course":
        base["course_code"] = course_code or facts.get("code")
        base["recent_professors"] = list(facts.get("recent_professors") or [])[:RECENT_PROFESSORS_MAX]
        base.update(rating=facts.get("avg_rating"), difficulty=facts.get("avg_difficulty"),
                    would_take_again_pct=None, total_reviews=None)
        return base
    codes = [c.split()[0] for c in (facts.get("courses") or []) if isinstance(c, str) and c.split()]
    base["courses"] = codes[:PROFESSOR_COURSES_MAX]
    base.update(rating=facts.get("avg_rating"), difficulty=facts.get("difficulty"),
                would_take_again_pct=facts.get("would_take_again_pct"),
                total_reviews=facts.get("total_reviews"))
    return base
