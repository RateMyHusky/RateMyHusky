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

# Optional bullet, numbering or markdown before the tag, an optional entity number with any
# decoration after it, the tag, then the colon with any bold or underline markers around it:
# "**ANSWER:** a", "- **rmp:** b", "• E2 Reddit: c", "1. RMP: d", "[E1] RMP: e", "**E1** RMP: f",
# "E1 - RMP: g", "E1: RMP: h", "__RMP:__ i", "### ANSWER: j".
_TAG = re.compile(
    r"^[\s\-*•·>#_\[\]\d.)]*(?:E(\d+)[\s*_\-:\])]*)?(ANSWER|RMP|REDDIT)[\s*_]*:[\s*_]*", re.I)
# A tag the format doesn't use ("NOTE:", "SUMMARY:"): its line is dropped, not glued onto the
# line above.
_OTHER_TAG = re.compile(r"^[\s\-*•·>#_\[\]\d.)]*[A-Z][A-Z0-9 ]{1,15}[\s*_]*:")
# A site or entity tag written some other way ("RMP (RateMyProfessor):", "Reddit users:",
# "RateMyProfessors:"): a colon near the start with a site or entity name before it. Its line is
# dropped too, since gluing it onto the line above would credit one site with the other's words.
_LOOSE_TAG = re.compile(r"\b(?:rmp|reddit|ratemyprofessors?|e\d+)\b", re.I)
_LOOSE_TAG_SPAN = 40


def _is_loose_tag(line):
    colon = line.find(":")
    return 0 <= colon <= _LOOSE_TAG_SPAN and bool(_LOOSE_TAG.search(line[:colon]))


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


# Bold, italic or underline markers left around card text ("**Yes, she is good.**").
_EDGE_MARKS = "*_ \t"
# An untagged first line counts as the answer only if it reads like one: it ends a sentence
# (citations may follow the stop), or it is long enough not to be a heading or a name.
_SENTENCE_END = re.compile(r"[.!?][\"'”’)]*(?:\s*\[\d+\])*$")
_ANSWER_MIN_WORDS = 6


def _answer_like(text):
    if text.endswith(":"):
        return False                    # a lead-in to the lines below, not an answer
    return bool(_SENTENCE_END.search(text)) or len(text.split()) >= _ANSWER_MIN_WORDS


def parse_reply(text, n_entities):
    """{"summary", "lines": [{"entity" (0-based), "source", "text"}]} from a tagged reply, or
    None when it has no answer line or an empty one (the caller then shows the reply as a
    paragraph). The answer line is the ANSWER line, or else an untagged first line followed by
    at least one site line."""
    summary = None
    order = []          # (entity, source) keys in the order first seen
    texts = {}          # key -> list of text pieces
    current = None      # the key of the last site line, or None when it was dropped
    untagged = False    # the summary came from an untagged first line, not an ANSWER line
    first = True        # no non-empty line seen yet
    for raw_line in (text or "").splitlines():
        if not raw_line.strip():
            continue
        was_first, first = first, False
        m = _TAG.match(raw_line)
        if not m:
            if _OTHER_TAG.match(raw_line) or _is_loose_tag(raw_line):
                current = None
            elif summary is None and was_first:
                # gpt-oss-120b often writes the answer sentence without its ANSWER tag. Only
                # the very first line, so neither text under a dropped tag nor a missed site
                # tag lands here, and only if it reads like an answer, not a heading or name.
                # The answer line isn't site-checked, so anything else must not become it.
                candidate = raw_line.strip(_EDGE_MARKS + "#")
                if _answer_like(candidate):
                    summary, untagged = candidate, True
            elif current is not None:
                texts[current].append(raw_line)
            continue
        num, tag, rest = m.group(1), m.group(2).upper(), raw_line[m.end():]
        if tag == "ANSWER":
            # The summary is the ANSWER line alone: it isn't site-checked like the site lines,
            # so nothing after it may join it. A second ANSWER line is ignored; an ANSWER line
            # replaces an untagged first line.
            if summary is None or untagged:
                summary, untagged = rest, False
            current = None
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
    summary = _squash(summary).strip(_EDGE_MARKS)
    if not summary:
        return None                     # no ANSWER line, or an empty one: no direct answer
    lines = [{"entity": e, "source": s,
              "text": _squash(" ".join(p.strip(_EDGE_MARKS) for p in texts[(e, s)]))}
             for e, s in order]
    lines = [l for l in lines if l["text"]]
    if untagged and not lines:
        return None                     # untagged text and no site line: a plain paragraph
    return {"summary": summary, "lines": lines}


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


def _paragraph_label(num, tag, names):
    """What a tag becomes in the paragraph fallback, worded like flat_answer's labels."""
    if tag == "ANSWER":
        return ""
    label = SOURCE_LABEL[tag.lower()]
    if num is None or (names is not None and len(names) == 1 and num == "1"):
        return f"On {label}: "
    k = int(num)
    if names is not None and len(names) > 1 and 1 <= k <= len(names):
        return f"{names[k - 1]}, on {label}: "
    return f"E{k} on {label}: "         # no name to give it: keep the id


def strip_tags(text, names=None):
    """A reply that didn't parse, as one paragraph with lines joined. Each site tag becomes a
    label ("On Reddit:", "Sam Okafor, on Reddit:", or "E2 on Reddit:" without names), so the
    reader still knows whose words each part summarizes; ANSWER tags are dropped."""
    pieces = [_TAG.sub(lambda m: _paragraph_label(m.group(1), m.group(2).upper(), names),
                       line, count=1)
              for line in (text or "").splitlines()]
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
                # The read models default a professor with no ratings to 0: show "No ratings
                # yet", not "0 ratings".
                total_reviews=facts.get("total_reviews") or None)
    return base
