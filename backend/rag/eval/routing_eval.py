"""Score Ask's classifier (GroqAdapter.classify) live on a labelled set, routing_set.json:
which tool or gate status each question gets, whether the classifier passes every name in
the list for its kind, and what Ask then finds from its reply (chat_question.route_mentions,
scored as entity_eval scores names). Replies are kept under a run label, so a changed
prompt can be compared with an earlier run.

Each question in routing_set.json has:
    q       the question
    route   the acceptable routes: a tool (chat_question.TOOL_KINDS), "none" (on topic but no
            tool), or a gate status (site_help_llm, off_topic, injection_blocked)
    names   what it names, as entity_eval labels ("slug:x", "code:X", "surname:x", "title:x")

This calls Groq: each question costs one classifier call (about 900 tokens of gpt-oss-20b,
on the same keys as production, whose free daily limit is about 200k). Replies are kept in
routing_replies.local.json under the run's label, so a rerun only asks what it hasn't, and
--score scores every kept run with no call at all.

Run from backend/:
    python -m rag.eval.routing_eval --live                      # label "current"
    python -m rag.eval.routing_eval --live --label new-prompt --limit 5
    python -m rag.eval.routing_eval --score --errors 20
"""
import argparse
import json
import os
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, "..", ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from rag.chat_gate import gate  # noqa: E402
from rag.chat_question import TOOL_KINDS, route_mentions  # noqa: E402
from rag.eval import entity_eval as ev  # noqa: E402
from rag.name_resolver import find_mentions, resolve  # noqa: E402

SET_FILE = os.path.join(HERE, "routing_set.json")
REPLIES_FILE = os.path.join(HERE, "routing_replies.local.json")


def load_set(path=SET_FILE):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_replies(path=REPLIES_FILE):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_replies(replies, path=REPLIES_FILE):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(replies, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def route_of(g):
    """The route a gate reply takes: its tool, "none" with no tool, or the gate status."""
    if g.get("ok"):
        return g.get("tool") if g.get("tool") in TOOL_KINDS else "none"
    return g.get("status")


def listed(item, g, catalog):
    """Per label: "listed" when the classifier passed a name for it in the list for its kind,
    "wrong_list" when only in the other kind's list, else "left_out"."""
    out = []
    for label in item["names"]:
        kind = ev._label_kind(label)
        other = "course" if kind == "professor" else "professor"

        def finds(names, as_kind):
            return any(ev.label_matches(label, e, catalog) for n in names
                       for e in resolve(n, catalog, as_kind).candidates)
        own = g.get("professors" if kind == "professor" else "courses") or []
        theirs = g.get("courses" if kind == "professor" else "professors") or []
        if finds(own, kind):
            out.append("listed")
        elif finds(theirs, kind) or finds(theirs, other):
            out.append("wrong_list")
        else:
            out.append("left_out")
    return out


def gate_mentions(g):
    """mentions(item, catalog) for entity_eval.score_decisions: what handle_question looks up
    for gate reply g (chat_question.route_mentions)."""
    def mentions(item, catalog):
        if not g.get("ok"):
            return []
        _tool, found = route_mentions(
            g, lambda names, kinds: find_mentions(item["q"], names, catalog, kinds=kinds))
        return found
    return mentions


def score(items, replies, catalog):
    """{label: summary} for every kept run with a reply to every item."""
    out = {}
    for label, kept in replies.items():
        if not all(i["q"] in kept for i in items):
            continue
        s, errors = Counter(), []
        for item in items:
            g = kept[item["q"]]
            route = route_of(g)
            s["questions"] += 1
            s["tokens"] += g.get("tokens_used", 0) or 0
            s["gate_error"] += route == "gate_error"
            right_route = route in item["route"]
            s["route_right"] += right_route
            marks = listed(item, g, catalog)
            s.update(marks)
            s["labels"] += len(marks)
            if not right_route or any(m != "listed" for m in marks):
                errors.append({"q": item["q"], "want": item["route"], "got": route,
                               "professors": g.get("professors"), "courses": g.get("courses"),
                               "marks": marks})
        both = [i for i in items if len({ev._label_kind(label) for label in i["names"]}) == 2]
        found, _ = ev.score_decisions(catalog, items, mentions=lambda i, c: gate_mentions(kept[i["q"]])(i, c))
        found_both, _ = ev.score_decisions(catalog, both, mentions=lambda i, c: gate_mentions(kept[i["q"]])(i, c))
        out[label] = {"stats": s, "errors": errors, "found": found, "found_both": found_both}
    return out


def report(summary, show_errors=0):
    lines = []
    for run, r in summary.items():
        s, f, fb = r["stats"], r["found"], r["found_both"]
        lines.append(f"{run}: route right {s['route_right']}/{s['questions']}  names listed "
                     f"{s['listed']}/{s['labels']} (left out {s['left_out']}, wrong list "
                     f"{s['wrong_list']})  gate errors {s['gate_error']}  tokens {s['tokens']} "
                     f"({s['tokens'] // max(s['questions'], 1)}/question)")
        for label, x in (("Ask finds, all", f), ("Ask finds, both kinds", fb)):
            lines.append(f"    {label:<22} answered {x['answered_right']}  asked {x['asked_right']}"
                         f"  nothing {x['nothing']}/{x['labels']}  wrong {x['wrong']}  false "
                         f"answer {x['false_answer']}")
        for e in r["errors"][:show_errors]:
            lines.append(f"      x {e['q']!r}: want {e['want']} got {e['got']} professors "
                         f"{e['professors']} courses {e['courses']} {e['marks']}")
    return "\n".join(lines)


def make_adapter():
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BACKEND, ".env"))
    from rag.key_pool import KeyPool, load_entries
    from rag.llm_adapter import GroqAdapter
    entries = load_entries()
    if not entries:
        raise SystemExit("No Groq key: set groq1 (or GROQ_API_KEYS) in backend/.env")
    return GroqAdapter(KeyPool(entries))


def run_live(items, label, replies, limit=None, pace=8.0, adapter_for=make_adapter,
             sleep=time.sleep, save=save_replies):
    """Ask the classifier what run `label` doesn't hold yet, at most limit new questions,
    one call every `pace` seconds (Groq's per-minute token limit). A gate_error is retried
    once after a pause; a second one is kept as the reply."""
    adapter = adapter_for()
    kept = replies.setdefault(label, {})
    todo = [i for i in items if i["q"] not in kept][:limit]
    for n, item in enumerate(todo, 1):
        g = gate(item["q"], adapter)
        if g.get("status") == "gate_error":
            sleep(max(pace, 30))
            g = gate(item["q"], adapter)
        kept[item["q"]] = g
        save(replies)
        print(f"  {label} {n}/{len(todo)} {route_of(g):<16} {item['q'][:60]}")
        sleep(pace)
    return replies


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="call Groq for replies not kept yet")
    mode.add_argument("--score", action="store_true", help="score kept replies, no calls")
    ap.add_argument("--label", default="current", help="the run the replies are kept under")
    ap.add_argument("--limit", type=int, default=None, help="at most this many new calls")
    ap.add_argument("--pace", type=float, default=8.0, help="seconds between calls")
    ap.add_argument("--errors", type=int, default=0)
    args = ap.parse_args(argv)
    items = load_set()
    replies = load_replies()
    if args.live:
        run_live(items, args.label, replies, args.limit, args.pace)
    catalog = ev.load_catalog_file(ev.CATALOG_FILE)
    summary = score(items, replies, catalog)
    if not summary:
        print("No run has a reply to every question yet.")
    print(report(summary, args.errors))


if __name__ == "__main__":
    main()
