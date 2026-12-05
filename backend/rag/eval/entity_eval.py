"""Score what Ask decides about the names in a question (rag/name_resolver.py) on a labelled
question set, with no LLM call and no database: the catalog comes from a snapshot
(entity_snapshot.py), built with the same rag.name_catalog Ask runs on.

Each question in entity_set.json (and any entity_set*.local.json beside it) has:
    q       the question
    names   what it names: "slug:<professor>", "code:<COURSE>", "surname:<folded>" (any
            professor with that surname: the question doesn't say which), or
            "title:<folded title>" (a title several courses share). [] = names no one.
            "slug:a|slug:b": either one (the catalog lists the same person twice).
    help    optional, site help topic ids it should get: a list, "registry" (what the
            registry matches when no one is named) or "named" (what a question that
            names someone gets: site_help.NAMED_TOPICS only).
    hints   optional, the names a classifier would take from the question, verbatim; without
            them the question is scored on what Ask finds in its own words.
    tool, professors, courses
            optional, the classifier's tool (llm_adapter.ASK_TOOLS) and its names per kind.
            Without them the tool comes from the labels (professor_info when a professor is
            named, course_info when only courses are, both in turn when no one is) and each
            hint is listed under the kind of the label it resolves to (classifier_replies).
    tags    free labels for grouping the report.

Names are looked up as handle_question looks them up for that tool (chat_question.
tool_lookup): a professor_info hint never resolves to a course, and the reverse.

Per question, each name Ask settles on is:
    answered_right   answered about an entity a label names
    asked_right      asked which, with an entity a label names among the choices
    wrong            answered or asked about entities no label names
    false_answer     answered or asked about someone in a question that names no one
    junk_left_alone  a name the catalog has no one for (no harm done)
and each label no answer or choice covers is "nothing".

Run from backend/:
    python -m rag.eval.entity_eval
    python -m rag.eval.entity_eval --errors 40      # list what went wrong

The classifier itself is not run: "hints" stand in for it.
"""
import argparse
import glob
import json
import os
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from rag import entity_mentions, site_help  # noqa: E402
from rag.name_catalog import build_catalog, name_words, title_words  # noqa: E402
from rag.chat_question import TOOL_KINDS, tool_lookup  # noqa: E402
from rag.name_resolver import KINDS, decide, find_mentions, resolve  # noqa: E402

CATALOG_FILE = os.path.join(HERE, "entity_catalog.json")
SET_FILES = [os.path.join(HERE, "entity_set.json")]
LOCAL_SET_GLOB = os.path.join(HERE, "entity_set*.local.json")


def load_set(paths):
    items = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for item in json.load(f):
                item = dict(item)
                item.setdefault("source", os.path.basename(path))
                items.append(item)
    return items


def load_catalog_file(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return build_catalog(data["professors"], data["courses"], data.get("aliases", []))


def label_matches(label, entity, catalog):
    """A label ("slug:x", "code:X", "surname:x", "title:x", or alternatives "a|b") names
    entity."""
    for alt in label.split("|"):
        kind, _, value = alt.partition(":")
        if kind == "slug" and entity.kind == "professor" and entity.id == value:
            return True
        if kind == "code" and entity.kind == "course" and entity.id == value:
            return True
        if kind == "surname" and entity.kind == "professor" and value in {
                (name_words(n, typed=False) or [""])[-1] for n in (entity.name, entity.name_key)}:
            return True
        if kind == "title" and entity.kind == "course" and \
                " ".join(title_words(entity.name)) == value:
            return True
    return False


def _label_kind(label):
    return "professor" if label.split(":", 1)[0] in ("slug", "surname") else "course"


def _hint_kind(hint, want, catalog, default):
    """The kind a classifier would list hint as: that of the label it resolves to (a
    professor's first), else default."""
    for kind in KINDS:
        if any(label_matches(label, e, catalog) for label in want
               for e in resolve(hint, catalog, kind).candidates):
            return kind
    return default


def classifier_replies(item, catalog):
    """The classifier replies item stands in for: gate dicts with a tool and names per kind,
    as llm_adapter.classify returns them. An item's own "tool", "professors" and "courses"
    win. Otherwise the tool comes from its labels (a professor named: professor_info; only
    courses: course_info) and each hint goes under the kind of the label it resolves to. A
    question that names no one is read once as each name tool, so a false answer under either
    counts."""
    want = list(item["names"])
    if "tool" in item:
        tools = [item["tool"]]
    elif any(_label_kind(label) == "professor" for label in want):
        tools = ["professor_info"]
    elif want:
        tools = ["course_info"]
    else:
        tools = ["professor_info", "course_info"]
    replies = []
    for tool in tools:
        own = TOOL_KINDS.get(tool, ("professor",))[:1] or ("professor",)
        listed = {"professor": list(item.get("professors", [])),
                  "course": list(item.get("courses", []))}
        if "professors" not in item and "courses" not in item:
            for hint in item.get("hints", []):
                listed[_hint_kind(hint, want, catalog, own[0])].append(hint)
        replies.append({"ok": True, "tool": tool, "professors": listed["professor"],
                        "courses": listed["course"]})
    return replies


def mentions_for(item, catalog):
    """The Mentions Ask finds for item, looked up the way handle_question looks them up
    (chat_question.tool_lookup) for each classifier reply item stands in for. q's own words
    are also read as every kind its labels name, as they are once the classifier lists a name
    of that kind (hints may leave one out). A name found under more than one reply counts
    once per different answer, and not as junk when another reply found someone."""
    found, seen = [], set()
    label_kinds = tuple(dict.fromkeys(_label_kind(label) for label in item["names"]))
    for gate in classifier_replies(item, catalog):
        tool, names, kinds = tool_lookup(gate)
        if tool == "course_search":
            continue
        if kinds is not None:
            kinds = kinds + tuple(k for k in label_kinds if k not in kinds)
        for m in find_mentions(item["q"], names, catalog, kinds=kinds):
            key = (m.text.lower(), frozenset(m.ids))
            if key not in seen:
                seen.add(key)
                found.append(m)
    named = {m.text.lower() for m in found if m.ids}
    return [m for m in found if m.ids or m.text.lower() not in named]


def score_decisions(catalog, items):
    stats, errors = Counter(), []
    for item in items:
        want = list(item["names"])
        covered, bad = set(), []
        for m in mentions_for(item, catalog):
            d = decide(m, [])
            entities = [d.entity] if d.kind == "answer" else list(d.candidates)
            if not entities:
                stats["junk_left_alone"] += 1
                continue
            hit = {label for label in want for e in entities if label_matches(label, e, catalog)}
            if hit:
                covered |= hit
                stats["answered_right" if d.kind == "answer" else "asked_right"] += 1
            else:
                stats["false_answer" if not want else "wrong"] += 1
                bad.append(f"{d.kind} {m.text!r} -> {[e.id for e in entities][:4]}")
        missed = [label for label in want if label not in covered]
        stats["nothing"] += len(missed)
        stats["labels"] += len(want)
        stats["questions"] += 1
        if bad or missed:
            errors.append({"q": item["q"], "bad": bad, "missed": missed,
                           "hints": item.get("hints")})
    return stats, errors


def expected_help(item):
    want = item.get("help")
    if want == "registry":
        return [h.entry.id for h in site_help.matches(item["q"])]
    if want == "named":
        return [h.entry.id for h in site_help.matches(item["q"], only=site_help.NAMED_TOPICS)]
    return want


def score_help(items, catalog):
    """The site help topics the /api/chat route offers for each question."""
    stats, errors = Counter(), []
    names = catalog.site_help_names()
    for item in items:
        want = expected_help(item)
        if want is None:
            continue
        hits = site_help.matches(item["q"])
        if hits:
            hits = entity_mentions.site_help_hits(item["q"], names)
        got = [h.entry.id for h in hits]
        stats["scored"] += 1
        if got == want:
            stats["right"] += 1
        else:
            kind = "lost_help" if want and not got else "extra_help" if got and not want \
                else "different"
            stats[kind] += 1
            errors.append({"q": item["q"], "want": want, "got": got, "kind": kind})
    return stats, errors


def long_input_ms(catalog, chars=500):
    q = ("Is Guha good for Foundations of Data Science and " * 20)[:chars]
    t0 = time.perf_counter()
    find_mentions(q, ["Guha", "Foundations of Data Science"], catalog)
    return int((time.perf_counter() - t0) * 1000)


def _line(label, s):
    return (f"  {label:<22} questions {s['questions']:>3}  answered right {s['answered_right']:>3}"
            f"  asked right {s['asked_right']:>3}  wrong {s['wrong']:>2}  false answer "
            f"{s['false_answer']:>2}  nothing {s['nothing']:>3}/{s['labels']:<3}  junk left alone "
            f"{s['junk_left_alone']}")


def report(catalog, items, show_errors):
    lines = []
    t0 = time.perf_counter()
    for label, group in (("with classifier hints", [i for i in items if "hints" in i]),
                         ("question words only", [i for i in items if "hints" not in i])):
        s, errors = score_decisions(catalog, group)
        lines.append(_line(label, s))
        for e in errors[:show_errors]:
            lines.append(f"      x {e['q']!r} hints {e['hints']}: "
                         + "; ".join(e["bad"] + [f"missed {m}" for m in e["missed"]]))
    lines.append(f"  ({int((time.perf_counter() - t0) * 1000)} ms for the set; a 500-character "
                 f"question {long_input_ms(catalog)} ms)")
    s, errors = score_help(items, catalog)
    lines.append(f"  site help              right {s['right']}/{s['scored']}  lost "
                 f"{s['lost_help']}  extra {s['extra_help']}  different {s['different']}")
    for e in errors[:show_errors]:
        lines.append(f"      x {e['q']!r}: want {e['want']} got {e['got']} ({e['kind']})")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalog", default=CATALOG_FILE)
    ap.add_argument("--set", action="append", dest="sets",
                    help="labelled set (default: entity_set.json and entity_set*.local.json)")
    ap.add_argument("--errors", type=int, default=0, help="list up to N misses per group")
    args = ap.parse_args(argv)
    if not os.path.exists(args.catalog):
        raise SystemExit(f"{args.catalog} is missing: run python -m rag.eval.entity_snapshot")
    catalog = load_catalog_file(args.catalog)
    items = load_set(args.sets or SET_FILES + sorted(glob.glob(LOCAL_SET_GLOB)))
    print(f"{len(items)} questions, {len(catalog.professors)} professors, "
          f"{len(catalog.courses)} courses")
    print(report(catalog, items, args.errors))


if __name__ == "__main__":
    main()
