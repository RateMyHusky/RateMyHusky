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


def test_the_stand_in_lists_each_hint_under_its_labels_kind():
    item = {"q": "is CS3500 with Guha hard", "names": ["code:CS3500", "slug:olin-guha"],
            "hints": ["CS3500", "Guha"]}
    [reply] = ev.classifier_replies(item, CAT)
    assert (reply["tool"], reply["professors"], reply["courses"]) == (
        "professor_info", ["Guha"], ["CS3500"])
    [reply] = ev.classifier_replies({"q": "is cs3500 hard", "names": ["code:CS3500"]}, CAT)
    assert reply["tool"] == "course_info"


def test_a_question_naming_no_one_is_read_as_each_name_tool():
    tools = [r["tool"] for r in ev.classifier_replies({"q": "is it hard", "names": []}, CAT)]
    assert tools == ["professor_info", "course_info"]


def test_an_items_own_tool_and_names_win():
    item = {"q": "is Data Science good", "names": [], "hints": ["Data Science"],
            "tool": "professor_info", "professors": ["Data Science"]}
    [reply] = ev.classifier_replies(item, CAT)
    assert (reply["professors"], reply["courses"]) == (["Data Science"], [])


def test_names_are_looked_up_as_the_tool_says_not_as_either_kind():
    # Read as either kind, "Data Science" is the course DS2000: a false answer here. As a
    # professor_info name it is no one, as handle_question looks it up.
    item = {"q": "is Data Science good", "names": [], "tool": "professor_info",
            "professors": ["Data Science"]}
    stats, _ = ev.score_decisions(CAT, [item])
    assert (stats["false_answer"], stats["junk_left_alone"]) == (0, 1)
    stats, _ = ev.score_decisions(CAT, [dict(item, tool="course_info", professors=[],
                                             courses=["Data Science"])])
    assert stats["false_answer"] == 1


def test_a_course_search_looks_no_name_up():
    item = {"q": "what are the easiest English courses", "names": [], "tool": "course_search",
            "hints": ["English"]}
    assert ev.mentions_for(item, CAT) == []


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
