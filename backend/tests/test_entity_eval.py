"""The name eval (rag/eval/entity_eval.py): it scores what Ask decides for each name, on the
same resolver Ask runs, and the committed labelled set stays well formed. The real catalog
snapshot is gitignored, so nothing here needs it."""
import json
import os

import pytest

from rag.eval import entity_eval as ev
from tests.name_catalog_fixture import CAT


@pytest.mark.parametrize("label, entity_id, want", [
    ("slug:olin-guha", "olin-guha", True),
    ("slug:ann-lee|slug:jung-lee", "jung-lee", True),
    ("surname:lee", "ann-lee", True),
    ("surname:lee", "olin-guha", False),
    ("code:CS3500", "CS3500", True),
    ("title:discrete structures", "CS5002", True),
    ("title:discrete structures", "CS3500", False),
])
def test_label_matches(label, entity_id, want):
    entity = CAT.professors.get(entity_id) or CAT.courses[entity_id]
    assert ev.label_matches(label, entity, CAT) is want


def test_scoring_counts_each_outcome():
    items = [
        {"q": "is Olin Guha hard", "names": ["slug:olin-guha"]},               # answered right
        {"q": "is Lee good", "names": ["surname:lee"], "hints": ["Lee"]},      # asked right
        {"q": "is Anna Kim good", "names": [], "hints": ["Anna Kim"]},         # false: asked
        {"q": "is Zzyzx good", "names": [], "hints": ["Zzyzx"]},               # junk left alone
        {"q": "is CS3500 with Guha hard", "names": ["code:CS3500", "slug:jung-lee"],
         "hints": ["Guha"]},            # CS3500 right, Guha wrong, Jung Lee nothing
    ]
    stats, errors = ev.score_decisions(CAT, items)
    assert (stats["answered_right"], stats["asked_right"], stats["false_answer"],
            stats["junk_left_alone"], stats["wrong"], stats["nothing"]) == (2, 1, 1, 1, 1, 1)
    assert {e["q"] for e in errors} == {"is Anna Kim good", "is CS3500 with Guha hard"}


def test_site_help_is_scored_on_the_catalogs_names():
    items = [{"q": "how do I report a bug", "names": [], "help": ["report"]},
             {"q": "summarize the reviews for Guha", "names": ["slug:olin-guha"], "help": []}]
    stats, errors = ev.score_help(items, CAT)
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
