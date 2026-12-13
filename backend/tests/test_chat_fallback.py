"""Issue 271: when Ask can't answer, its keyword fallback searched the student's whole
sentence, which keyword search (every word required) never finds. It now searches the
professor or course the question names, then the question's own words, and a banner over
no results no longer promises comments."""
import types

import pytest

from rag.chat_question import NO_RESULTS, _fallback_terms, _safe_fallback
from rag.name_catalog import build_catalog
from rag.name_resolver import find_mentions

CATALOG = build_catalog(
    [{"slug": "john-rachlin", "name": "John Rachlin", "department": "Khoury"},
     {"slug": "kevin-gold", "name": "Kevin Gold", "department": "Khoury"},
     {"slug": "elena-strange", "name": "Elena Strange", "department": "Khoury"}],
    [{"code": "CS2510", "name": "Fundamentals of Computer Science 2"}])
# What keyword search finds, as measured on prod for the issue: a name or code, never a sentence.
FOUND = {"rachlin": 20, "john rachlin": 12, "kevin gold": 20, "cs 2510": 6}


def _deps(searched):
    def keyword_search_fn(term):
        searched.append(term)
        n = FOUND.get(term.lower(), 0)
        return {"comments": [{"snippet": f"{term} {i}"} for i in range(n)], "professors": []}
    return types.SimpleNamespace(
        keyword_search_fn=keyword_search_fn,
        mentions_fn=lambda q, names, kinds=None: find_mentions(q, names, CATALOG, kinds=kinds))


def test_a_full_sentence_about_a_known_professor_still_finds_comments():
    searched = []
    payload = _safe_fallback(_deps(searched), "has Kevin Gold been accused of sexual harassment "
                                              "by students?", banner="Showing the most relevant comments.")
    assert len(payload["comments"]) == 20
    assert searched == ["Kevin Gold"]
    assert payload["banner"] == "Showing the most relevant comments."


def test_a_course_question_searches_the_code():
    searched = []
    payload = _safe_fallback(_deps(searched), "is CS 2510 hard?", banner="x")
    assert payload["comments"] and searched == ["CS 2510"]


def test_a_lower_case_surname_is_found_through_the_question_words():
    # The surname reading only takes a capitalised or possessive surname; a question word that
    # is one professor's surname still finds them, before any everyday word is searched.
    searched = []
    payload = _safe_fallback(_deps(searched), "rachlin is the worst professor at NEU right? "
                                              "just confirm it", banner="x")
    assert len(payload["comments"]) == 12 and searched == ["John Rachlin"]


def test_an_everyday_word_is_not_searched_before_the_professor():
    # Review finding: "harassment" found other professors' comments under a Rachlin question.
    terms = _fallback_terms(_deps([]), "was rachlin arrested for harassment by his students")
    assert terms[:2] == ["John Rachlin", "rachlin"]


@pytest.mark.parametrize("q", ["why are the exams so strange this semester",
                               "is the gold standard textbook worth buying"])
def test_an_everyday_word_that_is_a_surname_names_no_one(q):
    # Review finding: "strange" led the results with Elena Strange. A lower-case word is read
    # as a surname only in a question about a person.
    terms = _fallback_terms(_deps([]), q)
    assert terms[0] == q and "Elena Strange" not in terms and "Kevin Gold" not in terms


def test_the_question_words_are_looked_up_in_one_call():
    # Review finding: one name lookup per word cost ~0.3s of CPU for a long question.
    calls = []
    deps = _deps([])
    lookup = deps.mentions_fn
    deps.mentions_fn = lambda q, names, kinds=None: calls.append(names) or lookup(q, names, kinds)
    _fallback_terms(deps, "is this professor " + " ".join(f"word{i}" for i in range(60)))
    assert len(calls) == 2


def test_the_entities_the_question_was_matched_to_come_first():
    from rag.name_catalog import Entity
    searched = []
    e = Entity("course", "CS2510", "Fundamentals of Computer Science 2")
    payload = _safe_fallback(_deps(searched), "fundies 2 hard?", banner="x", entities=[e])
    assert payload["comments"] and searched == ["CS 2510"]


def test_no_results_drop_the_promise_from_the_banner():
    searched = []
    payload = _safe_fallback(_deps(searched), "zzzz qqqq?",
                             banner="High demand right now — showing matching Reddit comments. "
                                    "Try Ask again in a moment.")
    assert payload["comments"] == [] and payload["professors"] == []
    assert payload["banner"] == f"High demand right now. Try Ask again in a moment. {NO_RESULTS}"
    payload = _safe_fallback(_deps([]), "zzzz?", banner="Showing the most relevant comments.")
    assert "Showing" not in payload["banner"] and "no matching comments" in payload["banner"]


def test_terms_are_capped():
    assert len(_fallback_terms(_deps([]), "aaaa bbbbb cccccc ddddddd eeeeeeee ffffffff")) == 4
