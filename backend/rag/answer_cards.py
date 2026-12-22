"""Ask answer cards: turn the model's tagged reply into a one-line answer plus one short line
per site, and pick the facts a card may show.

The model replies in lines like
    ANSWER: one sentence answering the question [1]
    POINT: Workload | one topic, in one sentence [1][2]
    SIDE: Critical | one side of a split opinion [3]
    PICK: E1
with "E1 POINT:", "E2 POINT:" … when several professors or courses are compared. A POINT or
SIDE may cite either site; PICK names a comparison's better choice. The old site lines
("RMP: …", "REDDIT: …") still parse, for answers cached before the topic rows. Everything
here is pure (no I/O), so chat_answer and chat_question can share it and tests need no model.
"""
import re

_ON = {"true", "1", "yes", "on"}

# Optional bullet, numbering or markdown before the tag, an optional entity number with any
# decoration after it, the tag, then the colon with any bold or underline markers around it:
# "**ANSWER:** a", "- **rmp:** b", "• E2 Reddit: c", "1. RMP: d", "[E1] RMP: e", "**E1** RMP: f",
# "E1 - RMP: g", "E1: RMP: h", "__RMP:__ i", "### ANSWER: j".
_TAG = re.compile(
    r"^[\s\-*•·>#_\[\]\d.)]*(?:E(\d+)[\s*_\-:\])]*)?(ANSWER|RMP|REDDIT|POINT|SIDE|PICK)[\s*_]*:[\s*_]*", re.I)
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
# A POINT or SIDE line's "Label | text". The label is short: a longer lead before the bar is
# text, not a label.
_LABEL_MAX_WORDS = 4
_PICK = re.compile(r"E?(\d+)", re.I)


def _label_and_text(rest):
    label, bar, text = rest.partition("|")
    label = label.strip(_EDGE_MARKS + ":")
    if not bar or not label or len(label.split()) > _LABEL_MAX_WORDS:
        return "", rest.strip()
    return label, text.strip()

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
# A pair of emphasis markers around some text ("**clear**", "*Yes*", "__RMP:__"). Not a lone
# "5 * 3", and an underscore inside a word ("my_var_name") isn't one.
_EMPHASIS = re.compile(r"(?<![\w*])(\*\*|\*|__|_)(?=\S)(.+?)(?<=\S)\1(?![\w*])")
# A bullet, numbering or heading mark before the text ("- ", "1. ", "## "), but not "3.9".
_BULLET = re.compile(r"^\s*(?:[-*•·>#]+|\d+[.)])\s+")
# A markdown heading, or a line that is bold or underlined from end to end.
_HEADING = re.compile(r"^\s*#|^\s*(\*\*|__).*(\*\*|__)\s*$")
# An untagged first line counts as the answer only if it reads like one: it ends a sentence
# or a citation, or it is long enough not to be a heading or a name. A heading has to end a
# sentence.
_SENTENCE_END = re.compile(r"[.!?][\"'”’)]*(?:\s*\[\d+\])*$")
_CITE_END = re.compile(r"\[\d+\]$")
_ANSWER_MIN_WORDS = 6


def _answer_like(text, heading):
    if text.endswith(":"):
        return False                    # a lead-in to the lines below, not an answer
    if _SENTENCE_END.search(text):
        return True
    return not heading and (bool(_CITE_END.search(text)) or len(text.split()) >= _ANSWER_MIN_WORDS)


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
    pick = None         # PICK's entity (0-based), when it names one in range
    first = True        # no non-empty line seen yet
    for raw_line in (text or "").splitlines():
        if not raw_line.strip():
            continue
        was_first, first = first, False
        heading = bool(_HEADING.match(raw_line))
        line = _EMPHASIS.sub(r"\2", raw_line)
        m = _TAG.match(line)
        if not m:
            if _OTHER_TAG.match(line) or _is_loose_tag(line):
                current = None
            elif summary is None and was_first:
                # gpt-oss-120b often writes the answer sentence without its ANSWER tag. Only
                # the very first line, so neither text under a dropped tag nor a missed site
                # tag lands here, and only if it reads like an answer, not a heading or name.
                # The answer line isn't site-checked, so anything else must not become it.
                candidate = _BULLET.sub("", line).strip(_EDGE_MARKS + "#")
                if _answer_like(candidate, heading):
                    summary, untagged = candidate, True
            elif current is not None:
                texts[current].append(line)
            continue
        num, tag, rest = m.group(1), m.group(2).upper(), line[m.end():]
        if tag == "ANSWER":
            # The summary is the ANSWER line alone: it isn't site-checked like the site lines,
            # so nothing after it may join it. A second ANSWER line is ignored; an ANSWER line
            # replaces an untagged first line.
            if summary is None or untagged:
                summary, untagged = rest, False
            current = None
            continue
        if tag == "PICK":
            m_pick = _PICK.search(rest)
            k = int(m_pick.group(1)) - 1 if m_pick else -1
            if n_entities > 1 and 0 <= k < n_entities:
                pick = k
            current = None
            continue
        if n_entities > 1:
            entity = int(num) - 1 if num else -1
        else:
            entity = 0 if num in (None, "1") else -1
        if not 0 <= entity < max(n_entities, 1):
            current = None
            continue
        # A POINT or SIDE is its own row; site lines for the same site merge, as before.
        key = (entity, tag.lower()) if tag in ("RMP", "REDDIT") else (entity, tag.lower(), len(order))
        if key not in texts:
            order.append(key)
            texts[key] = []
        texts[key].append(rest)
        current = key
    summary = _squash(summary).strip(_EDGE_MARKS)
    if not summary:
        return None                     # no ANSWER line, or an empty one: no direct answer
    lines = []
    for key in order:
        text = _squash(" ".join(p.strip(_EDGE_MARKS) for p in texts[key]))
        if len(key) == 2:
            lines.append({"entity": key[0], "source": key[1], "text": text})
        else:
            label, body = _label_and_text(_EMPHASIS.sub(r"\2", text))
            lines.append({"entity": key[0], "source": None, "kind": key[1], "label": label,
                          "text": _squash(body).strip(_EDGE_MARKS)})
    lines = [l for l in lines if l["text"]]
    if untagged and not lines:
        return None                     # untagged text and no site line: a plain paragraph
    out = {"summary": summary, "lines": lines}
    if pick is not None:
        out["pick"] = pick
    return out


# A topic row that only says the comments say nothing ("No specific praise or criticism found
# in comments [5]"). The prompt asks the model to leave such a row out; it doesn't always.
_EMPTY_POINT = re.compile(
    r"^\W*(?:no (?:specific|real|clear|useful|direct)\b|nothing (?:specific|useful|notable)\b|"
    r"(?:reviews?|comments?|students?) (?:don'?t|do not|doesn'?t|does not) (?:say|mention|discuss)|"
    r"no (?:praise|criticism|comments?|reviews?) )", re.I)


# A row about the ratings themselves: the card already shows them, and the prompt says so.
_RATING_LABELS = {"rating", "ratings", "score", "scores", "overall", "stats"}


def drop_empty_points(lines):
    """The lines, without POINT rows that say nothing or only restate the ratings."""
    return [l for l in lines if not (l.get("kind") == "point" and (
        _EMPTY_POINT.search(l["text"]) or (l.get("label") or "").strip().lower() in _RATING_LABELS))]


# The verdict is read at a glance. The prompt asks for about 15 words and no numbers, and the
# model often writes 20-25 with the ratings in them, so the server tightens it: numbers in
# parentheses go ("(2.65 from 34 ratings)"), a closing ", difficulty 4.89/5 from 63 ratings"
# goes, and past VERDICT_MAX_WORDS it ends at its first clause break. The rows carry the reasons.
VERDICT_MAX_WORDS = 18
_NUMBER_PARENS = re.compile(r"\s*\([^)]*\d[^)]*\)")
_TRAILING_SCORE = re.compile(r",\s*[^,]*\d\s*/\s*5[^,]*?(?=(?:\s*\[\d+\])*\s*[.!?]?\s*$)")
_CLAUSE_BREAK = re.compile(r"\s*(?:;|\s[–—-]\s|:)\s+")
_CLAUSE_MIN_WORDS = 4


def tighten_verdict(summary):
    """summary as it is when nothing needs cutting; else cut, and ended with a full stop."""
    v = _TRAILING_SCORE.sub("", _NUMBER_PARENS.sub("", summary or ""))
    if len(v.split()) > VERDICT_MAX_WORDS:
        for m in _CLAUSE_BREAK.finditer(v):
            if len(v[:m.start()].split()) >= _CLAUSE_MIN_WORDS:
                v = v[:m.start()]
                break
    if v == (summary or ""):
        return summary
    v = re.sub(r"\s+([.,;:!?])", r"\1", _squash(v)).rstrip(" ,;:–—-")
    if v and not re.search(r"[.!?](?:\s*\[\d+\])*$", v):
        v += "."
    return v


def drop_mismatched(lines, source_of, entity_of):
    """Only the lines whose every [N] is a quote from that line's own entity, and for a site
    line from its own site (a POINT or SIDE may cite either). A line with no citation is
    dropped too: every line is a summary of quotes, so it needs one."""
    kept = []
    for line in lines:
        nums = [int(n) for n in _CITE.findall(line["text"])]
        if nums and all(1 <= n <= len(source_of)
                        and (line.get("source") is None or source_of[n - 1] == line["source"])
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
        if line.get("kind"):
            label = line.get("label") or ""
            if len(names) > 1:
                lead = f"{names[line['entity']]}, {label.lower()}: " if label else f"{names[line['entity']]}: "
            else:
                lead = f"{label}: " if label else ""
            parts.append(lead + text)
            continue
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


def strip_tags(text, names=None, source_of=None, entity_of=None):
    """A reply that didn't parse, as one paragraph with lines joined. Each site tag becomes a
    label ("On Reddit:", "Sam Okafor, on Reddit:", or "E2 on Reddit:" without names), so the
    reader still knows whose words each part summarizes; ANSWER tags are dropped.

    A label credits a site and an entity, so with names a site line for an unknown entity is
    dropped, and with source_of/entity_of so is one that fails drop_mismatched, exactly as in
    a card. Untagged text after a site line belongs to it, as in parse_reply."""
    n = len(names) if names else None
    items = []
    current = None
    for line in (text or "").splitlines():
        m = _TAG.match(line)
        if not m:
            if current is not None:
                current["text"] += " " + line
            else:
                items.append({"label": "", "text": line})
            continue
        num, tag, rest = m.group(1), m.group(2).upper(), line[m.end():]
        if tag == "ANSWER":
            items.append({"label": "", "text": rest})
            current = None
            continue
        if tag == "PICK":
            current = None
            continue
        entity = None
        if n is not None:
            if n > 1:
                entity = int(num) - 1 if num else -1
            else:
                entity = 0 if num in (None, "1") else -1
        if tag in ("POINT", "SIDE"):
            label, body = _label_and_text(_EMPHASIS.sub(r"\2", rest))
            current = {"label": f"{label}: " if label else "", "text": body,
                       "site": {"entity": entity, "source": None}}
        else:
            current = {"label": _paragraph_label(num, tag, names), "text": rest,
                       "site": {"entity": entity, "source": tag.lower()}}
        items.append(current)
    pieces = []
    for item in items:
        site = item.get("site")
        if site is not None and site["entity"] is not None:
            if not 0 <= site["entity"] < n:
                continue
            if source_of is not None and not drop_mismatched(
                    [{**site, "text": item["text"]}], source_of, entity_of):
                continue
        pieces.append(item["label"] + item["text"])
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
