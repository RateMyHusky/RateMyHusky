"""Score Ask's name detection (rag/entity_mentions.py) on a labelled question set, with no
LLM call and no database: the catalog comes from a snapshot (entity_snapshot.py).

Each question in entity_set.json (and any entity_set*.local.json beside it) has:
    q       the question
    names   what it names: "slug:<professor>", "code:<COURSE>", "surname:<folded>" (any
            professor with that surname: the question doesn't say which), or
            "title:<folded title>" (a title several courses share). [] = names no one.
            "slug:a|slug:b": either one (the catalog lists the same person twice).
    help    optional, site help topic ids it should get: a list, "registry" (what the
            registry matches when no one is named) or "named" (what a question that
            names someone gets: site_help.NAMED_TOPICS only).
    hints   optional, the names a classifier would take from the question, verbatim: scores
            name resolution (exact catalog match, then rag.name_match's closest match).
    tags    free labels for grouping the report.

Hints are resolved against the snapshot the way Ask would: a code, a whole course title, a
professor's full or first-and-last name, or a bare surname (which counts for any professor
with it). A hint that resolves to nothing the question names is a false hint.

Run from backend/:
    python -m rag.eval.entity_eval                       # the working tree
    python -m rag.eval.entity_eval --rev b351de2 --rev HEAD --rev WORKTREE
    python -m rag.eval.entity_eval --errors 40           # list what each system got wrong

Only the catalog half of name detection is scored here: the LLM classifier also proposes
names in production and is not run.
"""
import argparse
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from pipeline.names import search_fold  # noqa: E402
from rag import site_help  # noqa: E402

CATALOG_FILE = os.path.join(HERE, "entity_catalog.json")
SET_FILES = [os.path.join(HERE, "entity_set.json")]
LOCAL_SET_GLOB = os.path.join(HERE, "entity_set*.local.json")
_DASHES = re.compile(r"[-/–—]")


def fold_title(text):
    return search_fold(_DASHES.sub(" ", text or ""))


_SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}


class Catalog:
    """Resolves a hint to the labels it could mean."""

    def __init__(self, data):
        self.professors = data["professors"]
        self.courses = data["courses"]
        self.codes = set()
        self.by_name = defaultdict(set)      # folded full name, and first + last -> slugs
        self.by_last = defaultdict(set)
        self.by_title = defaultdict(set)     # folded title -> codes
        for p in self.professors:
            toks = search_fold(p["name"]).split()
            # name search matches every word typed: "Charles Cox" finds Charles Cox III
            while len(toks) > 1 and toks[-1] in _SUFFIXES:
                if len(toks) >= 2:
                    self.by_name[" ".join(toks)].add(p["slug"])
                toks = toks[:-1]
            if not toks:
                continue
            self.by_last[toks[-1]].add(p["slug"])
            if len(toks) >= 2:
                self.by_name[" ".join(toks)].add(p["slug"])
                self.by_name[f"{toks[0]} {toks[-1]}"].add(p["slug"])
        for c in self.courses:
            code = re.sub(r"\s+", "", c.get("code") or "").upper()
            if code:
                self.codes.add(code)
                if c.get("name"):
                    self.by_title[fold_title(c["name"])].add(code)

    def query_fn(self, sql, params=()):
        """Stands in for the database in entity_mentions.load_names."""
        return self.professors if "professors_catalog" in sql else self.courses

    def candidates(self, hint):
        out = set()
        squashed = re.sub(r"\s+", "", hint or "").upper()
        if squashed in self.codes:
            out.add("code:" + squashed)
        title = fold_title(hint)
        if title in self.by_title:
            out.add("title:" + title)
            out |= {"code:" + c for c in self.by_title[title]}
        name = search_fold(hint)
        toks = name.split()
        if name in self.by_name:
            out |= {"slug:" + s for s in self.by_name[name]}
            out.add("surname:" + toks[-1])
        elif len(toks) == 1 and name in self.by_last:
            out |= {"slug:" + s for s in self.by_last[name]}
            out.add("surname:" + name)
        return out


def load_set(paths):
    items = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for item in json.load(f):
                item = dict(item)
                item.setdefault("source", os.path.basename(path))
                items.append(item)
    return items


def load_module(rev):
    """entity_mentions as it was at git revision rev (WORKTREE: the file on disk)."""
    if rev == "WORKTREE":
        path = os.path.join(BACKEND, "rag", "entity_mentions.py")
    else:
        src = subprocess.run(["git", "show", f"{rev}:backend/rag/entity_mentions.py"],
                             cwd=BACKEND, capture_output=True, text=True, encoding="utf-8",
                             check=True).stdout
        fd, path = tempfile.mkstemp(suffix=".py", prefix=f"entity_mentions_{rev}_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(src)
    spec = importlib.util.spec_from_file_location(f"entity_mentions_{rev}", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    finally:
        if rev != "WORKTREE":
            os.remove(path)
    return mod


def systems(mod):
    """{name: q, names -> hints} for what this version of the module offers the Ask path."""
    out = {}
    if hasattr(mod, "ask_mentions"):
        out["strong"] = lambda q, n: [f["hint"] for f in mod.ask_mentions(q, n) if f["strong"]]
        out["all"] = lambda q, n: [f["hint"] for f in mod.ask_mentions(q, n)]
    else:
        try:
            mod.mentions("x", {}, strict=True)
            out["all"] = lambda q, n: mod.mentions(q, n, strict=True)
        except TypeError:
            out["all"] = lambda q, n: mod.mentions(q, n)
    return out


def help_ids(mod, q, names):
    """The site help topics the /api/chat route offers for q with this module."""
    hits = site_help.matches(q)
    if not hits:
        return []
    if hasattr(mod, "site_help_hits"):
        hits = mod.site_help_hits(q, names)
    else:
        named = getattr(mod, "names_someone", None) or mod.mentions
        if named(q, names):
            hits = site_help.matches(q, only=site_help.NAMED_TOPICS)
    return [h.entry.id for h in hits]


def expected_help(item):
    want = item.get("help")
    if want == "registry":
        return [h.entry.id for h in site_help.matches(item["q"])]
    if want == "named":
        return [h.entry.id for h in site_help.matches(item["q"], only=site_help.NAMED_TOPICS)]
    return want


def score_names(catalog, items, fn, names):
    stats = Counter()
    errors = []
    t0 = time.perf_counter()
    for item in items:
        want = set(item["names"])
        hints = fn(item["q"], names)
        found, exact, false = set(), set(), []
        for h in hints:
            cands = catalog.candidates(h)
            hit = {label for label in want if set(label.split("|")) & cands}
            if not hit:
                false.append(h)
            found |= hit
            entities = {c for c in cands if c.startswith(("slug:", "code:"))}
            for label in hit:
                if label.startswith(("surname:", "title:")) or entities <= set(label.split("|")):
                    exact.add(label)
        stats["questions"] += 1
        stats["expected"] += len(want)
        stats["found"] += len(found)
        stats["exact"] += len(exact)
        stats["hints"] += len(hints)
        stats["false_hints"] += len(false)
        stats["no_one_named"] += not want
        stats["no_one_named_clean"] += (not want and not hints)
        ok = found == want and not false
        stats["perfect"] += ok
        if not ok:
            errors.append({"q": item["q"], "want": sorted(want), "got": hints,
                           "missed": sorted(want - found), "false": false,
                           "tags": item.get("tags", [])})
    stats["ms"] = int((time.perf_counter() - t0) * 1000)
    return stats, errors


def score_help(items, mod, names):
    stats = Counter()
    errors = []
    for item in items:
        want = expected_help(item)
        if want is None:
            continue
        got = help_ids(mod, item["q"], names)
        stats["scored"] += 1
        if got == want:
            stats["right"] += 1
        else:
            kind = "lost_help" if want and not got else "extra_help" if got and not want \
                else "different"
            stats[kind] += 1
            errors.append({"q": item["q"], "want": want, "got": got, "kind": kind})
    return stats, errors


def _entities(labels):
    return {c for c in labels if c.startswith(("slug:", "code:"))}


def resolve(catalog, hint, closest_fn=None):
    """("exact" | "closest" | "asked" | "none", entity labels) for a hint, as retrieval
    would resolve it: the catalog's exact match first, then the closest match."""
    cands = catalog.candidates(hint)
    exact = _entities(cands)
    if exact:       # surname:/title: labels too, so "which Lee?" counts for a surname label
        return ("exact" if len(exact) == 1 else "asked"), cands
    found = closest_fn(hint) if closest_fn else None
    if not found or not found.get("matches"):
        return "none", set()
    if found["kind"] == "course":
        labels = {"code:" + m["code"] for m in found["matches"] if m.get("code")}
    else:
        labels = {"slug:" + m["slug"] for m in found["matches"]}
        if not found.get("sure", True):     # a revision before "sure" answered every one
            return "asked", labels
    return ("closest" if len(labels) == 1 else "asked"), labels


def score_resolution(catalog, items, closest_fn=None):
    """Per hint: answered about the right one, asked which with the right one listed,
    resolved to the wrong one, or found nothing (right only for a junk hint)."""
    stats, errors = Counter(), []
    for item in items:
        if "hints" not in item:
            continue
        want = set().union(*[set(label.split("|")) for label in item["names"]])             if item["names"] else set()
        for hint in item["hints"]:
            how, got = resolve(catalog, hint, closest_fn)
            stats["hints"] += 1
            if how == "none":
                outcome = "right_nothing" if not want else "nothing"
            elif got & want:
                outcome = "right_answer" if how in ("exact", "closest") else "right_asked"
            else:
                outcome = "wrong"
            stats[outcome] += 1
            if how == "closest":
                stats["used_closest"] += 1
            if outcome in ("nothing", "wrong"):
                errors.append({"q": item["q"], "hint": hint, "how": how, "got": sorted(got),
                               "want": sorted(want), "outcome": outcome})
    return stats, errors


def long_input_ms(fn, names, kb=6):
    q = " ".join(("data science and Guha " * 400).split())[:kb * 1024]
    t0 = time.perf_counter()
    fn(q, names)
    return int((time.perf_counter() - t0) * 1000)


def pct(a, b):
    return f"{100 * a / b:5.1f}%" if b else "   - "


def report(rev, catalog, items, show_errors):
    mod = load_module(rev)
    names = mod.load_names(catalog.query_fn)
    lines = [f"== {rev} =="]
    for name, fn in systems(mod).items():
        s, errors = score_names(catalog, items, fn, names)
        lines.append(
            f"  names/{name:<6} recall {pct(s['found'], s['expected'])}  exact "
            f"{pct(s['exact'], s['expected'])}  false hints {s['false_hints']:>3}/{s['hints']:<3} "
            f" no-name clean {s['no_one_named_clean']}/{s['no_one_named']}  perfect "
            f"{s['perfect']}/{s['questions']}  ({s['ms']} ms; 6 KB question "
            f"{long_input_ms(fn, names)} ms)")
        for e in errors[:show_errors]:
            lines.append(f"      x {e['q']!r}: want {e['want']} got {e['got']}"
                         + (f" missed {e['missed']}" if e["missed"] else "")
                         + (f" false {e['false']}" if e["false"] else ""))
    closest_fn = None
    if rev == "WORKTREE":
        from rag import name_match
        from rag.name_catalog import build_catalog
        cat = build_catalog(catalog.professors, catalog.courses)

        def closest_fn(h):
            found = name_match.closest(h, cat)
            if found:
                found = {**found, "matches": [
                    {"code": e.id} if e.kind == "course" else {"slug": e.id}
                    for e in found["matches"]]}
            return found
    for label, fn in (("exact only", None), ("+ closest", closest_fn)):
        if label == "+ closest" and fn is None:
            continue
        s, errors = score_resolution(catalog, items, fn)
        lines.append(
            f"  resolve/{label:<10} hints {s['hints']}: answered right {s['right_answer']}, "
            f"asked which (right one listed) {s['right_asked']}, junk left alone "
            f"{s['right_nothing']}, wrong {s['wrong']}, nothing {s['nothing']}")
        for e in errors[:show_errors]:
            lines.append(f"      x {e['q']!r} hint {e['hint']!r}: {e['outcome']} via {e['how']} "
                         f"got {e['got']} want {e['want']}")
    s, errors = score_help(items, mod, names)
    lines.append(f"  site help    right {s['right']}/{s['scored']}  lost {s['lost_help']}  "
                 f"extra {s['extra_help']}  different {s['different']}")
    for e in errors[:show_errors]:
        lines.append(f"      x {e['q']!r}: want {e['want']} got {e['got']} ({e['kind']})")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rev", action="append",
                    help="git revision of entity_mentions.py (WORKTREE = the file on disk); "
                         "repeat to compare")
    ap.add_argument("--catalog", default=CATALOG_FILE)
    ap.add_argument("--set", action="append", dest="sets",
                    help="labelled set (default: entity_set.json and entity_set*.local.json)")
    ap.add_argument("--errors", type=int, default=0, help="list up to N misses per system")
    args = ap.parse_args(argv)
    if not os.path.exists(args.catalog):
        raise SystemExit(f"{args.catalog} is missing: run python -m rag.eval.entity_snapshot")
    with open(args.catalog, encoding="utf-8") as f:
        catalog = Catalog(json.load(f))
    items = load_set(args.sets or SET_FILES + sorted(glob.glob(LOCAL_SET_GLOB)))
    print(f"{len(items)} questions, {len(catalog.professors)} professors, "
          f"{len(catalog.courses)} courses")
    for rev in args.rev or ["WORKTREE"]:
        print(report(rev, catalog, items, args.errors))


if __name__ == "__main__":
    main()
