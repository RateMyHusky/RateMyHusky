"""Ask follow-ups: a question that names no one and leans on the one before ("does he curve
exams?") is joined to it (chat_question.with_previous); a standalone one is not."""
import pytest

from rag.chat_question import is_follow_up, with_page, with_previous
from tests.test_ask_page import CATALOG, OOD, RACHLIN, _headers, _mentions, _run, client  # noqa: F401

PREV = "is John Rachlin good?"


@pytest.mark.parametrize("q", [
    "does he curve exams?", "Is the final exam online or in person", "any others?",
    "what about the homework?", "is it worth taking", "how is this class graded",
])
def test_follow_ups(q):
    assert is_follow_up(q)


@pytest.mark.parametrize("q", [
    "what's the hardest CS course?", "what are some courses that are easy",
    "What courses should I take as a poli sci business", "who teaches databases",
])
def test_standalone_questions(q):
    assert not is_follow_up(q)


def test_follow_up_joins_the_previous_question():
    assert (with_previous("does he curve exams?", PREV, _mentions)
            == "is John Rachlin good? Follow-up: does he curve exams?")


def test_standalone_question_is_not_joined():
    # Right after a Rachlin answer, a ranking question must not be answered about Rachlin.
    assert with_previous("what's the hardest CS course?", PREV, _mentions) == "what's the hardest CS course?"


def test_follow_up_naming_someone_is_not_joined():
    assert with_previous("what about Kevin Gold?", PREV, _mentions) == "what about Kevin Gold?"


def test_no_previous_or_too_long_is_left_alone():
    assert with_previous("does he curve exams?", None, _mentions) == "does he curve exams?"
    assert with_previous("does he curve exams?", "x " * 250, _mentions) == "does he curve exams?"


def test_failed_lookup_is_left_alone():
    def boom(q, names, kinds=None):
        raise RuntimeError("catalog down")
    assert with_previous("does he curve exams?", PREV, boom) == "does he curve exams?"


def test_page_is_not_added_when_the_previous_question_names_someone():
    asked = with_previous("does he curve exams?", PREV, _mentions)
    assert with_page(asked, OOD, _mentions) == asked


def test_follow_up_is_answered_about_the_previous_professor():
    payload, seen = _run("does he curve exams?", None, previous=PREV)
    assert seen["gate"] == ["is John Rachlin good? Follow-up: does he curve exams?"]
    assert seen["entities"] == ["john-rachlin"]
    assert payload["mode"] == "question"
    assert payload["asked_as"] == "is John Rachlin good? Follow-up: does he curve exams?"


def test_unchanged_question_carries_no_asked_as():
    payload, _ = _run("is John Rachlin good?", None, previous="who teaches CS3500?")
    assert "asked_as" not in payload


def test_follow_up_on_a_page_with_a_pronoun_chain_gets_the_page():
    # The previous question named no one either (it was answered about the page): the page
    # still applies to the joined question.
    payload, seen = _run("is the final online?", RACHLIN, previous="does he curve exams?")
    assert seen["gate"] == ["does he curve exams? Follow-up: is the final online? "
                            "(asked on the page for John Rachlin)"]
    assert seen["entities"] == ["john-rachlin"]


def test_route_passes_previous(client):
    c, seen = client
    c.post("/api/chat", json={"q": "does he curve?", "previous": "  is John Rachlin good?  "}, headers=_headers())
    assert seen["previous"] == "is John Rachlin good?"


@pytest.mark.parametrize("previous", ["", "   ", 3, ["x"], None])
def test_route_ignores_an_empty_or_bad_previous(client, previous):
    c, seen = client
    c.post("/api/chat", json={"q": "does he curve?", "previous": previous}, headers=_headers())
    assert "previous" not in seen
