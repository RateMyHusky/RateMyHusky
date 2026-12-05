"""The name-detection eval (rag/eval/entity_eval.py): its scoring on a tiny catalog, and the
shape of the committed labelled set. The real catalog snapshot is gitignored, so nothing
here needs it."""
import json
import os

import pytest

from rag.eval import entity_eval as ev

CATALOG = ev.Catalog({
    "professors": [{"slug": "olin-guha", "name": "Olin Guha"},
                   {"slug": "ann-lee", "name": "Ann Lee"}, {"slug": "bo-lee", "name": "Bo Lee"},
                   {"slug": "greg-x", "name": "Greg X"}, {"slug": "gregory-x", "name": "Gregory X"}],
    "courses": [{"code": "CS3500", "name": "Object-Oriented Design"},
                {"code": "CS1800", "name": "Discrete Structures"},
                {"code": "CS5002", "name": "Discrete Structures"}],
})


@pytest.mark.parametrize("hint, want", [
    ("cs 3500", {"code:CS3500"}),
    ("Object-Oriented Design", {"title:object oriented design", "code:CS3500"}),
    ("Discrete Structures", {"title:discrete structures", "code:CS1800", "code:CS5002"}),
    ("Olin Guha", {"slug:olin-guha", "surname:guha"}),
    ("Guha", {"slug:olin-guha", "surname:guha"}),
    ("Lee", {"slug:ann-lee", "slug:bo-lee", "surname:lee"}),
    ("Nobody", set()),
])
def test_hints_resolve_like_ask_would(hint, want):
    assert CATALOG.candidates(hint) == want


def test_scoring_counts_found_exact_and_false_hints():
    items = [
        {"q": "a", "names": ["slug:olin-guha"]},                 # found, exact
        {"q": "b", "names": ["slug:ann-lee"]},                   # found by "Lee", not exact
        {"q": "c", "names": []},                                  # a false hint
        {"q": "d", "names": ["slug:gregory-x|slug:greg-x"]},     # either entry counts
        {"q": "e", "names": ["code:CS3500"]},                    # missed
    ]
    hints = {"a": ["Guha"], "b": ["Lee"], "c": ["Guha"], "d": ["Greg X"], "e": []}
    stats, errors = ev.score_names(CATALOG, items, lambda q, n: hints[q], None)
    assert (stats["expected"], stats["found"], stats["exact"]) == (4, 3, 2)
    assert (stats["hints"], stats["false_hints"]) == (4, 1)
    assert (stats["no_one_named"], stats["no_one_named_clean"]) == (1, 0)
    assert stats["perfect"] == 3             # a vague but right hint is still right
    assert [e["q"] for e in errors] == ["c", "e"]


def test_the_working_tree_module_scores_end_to_end():
    mod = ev.load_module("WORKTREE")
    names = mod.load_names(CATALOG.query_fn)
    items = [{"q": "Is Olin Guha hard?", "names": ["slug:olin-guha"], "help": []},
             {"q": "how do I report a bug", "names": [], "help": ["report"]}]
    for fn in ev.systems(mod).values():
        stats, _ = ev.score_names(CATALOG, items, fn, names)
        assert stats["perfect"] == 2
    stats, errors = ev.score_help(items, mod, names)
    assert stats["right"] == 2, errors


def test_the_committed_set_is_well_formed():
    with open(os.path.join(os.path.dirname(ev.__file__), "entity_set.json"),
              encoding="utf-8") as f:
        items = json.load(f)
    assert len(items) >= 200
    seen = set()
    for item in items:
        assert item["q"].strip() and item["q"].lower() not in seen, item
        seen.add(item["q"].lower())
        for label in item["names"]:
            for alt in label.split("|"):
                kind, _, value = alt.partition(":")
                assert kind in {"slug", "code", "surname", "title"} and value, item
        help = item.get("help")
        assert help is None or help in ("registry", "named") or isinstance(help, list), item


def test_resolution_scoring_counts_each_outcome():
    items = [{"q": "a", "names": ["slug:olin-guha"], "hints": ["Olin Guha", "Olin Guja"]},
             {"q": "b", "names": [], "hints": ["the class"]},
             {"q": "c", "names": ["surname:lee"], "hints": ["Lee"]},
             {"q": "d", "names": ["code:CS3500"], "hints": ["Bo Lee"]}]
    closest = {"Olin Guja": {"kind": "professor", "matches": [{"slug": "olin-guha"}]}}
    stats, errors = ev.score_resolution(CATALOG, items, closest.get)
    assert (stats["right_answer"], stats["right_asked"], stats["right_nothing"],
            stats["wrong"], stats["used_closest"]) == (2, 1, 1, 1, 1)
    assert [e["hint"] for e in errors] == ["Bo Lee"]
