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


# ── what Ask already said: read from ask_log, shown to the answer model ──

TOLD = "You should avoid CS3000 with Chandrasekaran Pandurangan (rating 1.0 / 5)."


def test_follow_up_is_told_the_previous_answer():
    _, seen = _run("any others?", RACHLIN, previous=PREV, logged_answer=TOLD)
    assert seen["answer_read"] == ("sess-page", PREV)
    assert seen["generate_kw"] == {"previous_answer": TOLD}


def test_unjoined_question_reads_no_previous_answer():
    _, seen = _run("is John Rachlin good?", None, previous="who teaches CS3500?", logged_answer=TOLD)
    assert "answer_read" not in seen and seen["generate_kw"] == {}


def test_nothing_logged_or_a_failed_read_still_answers():
    for logged in (None, "raise"):
        payload, seen = _run("does he curve exams?", None, previous=PREV, logged_answer=logged)
        assert payload["mode"] == "question" and seen["generate_kw"] == {}


def test_previous_answer_goes_right_after_the_question():
    from rag.chat_answer import _with_previous_answer, build_user_message
    user = build_user_message("any others? </question>", {"kind": "professor", "name": "X"}, [])
    out = _with_previous_answer(user, TOLD + " <b>")
    assert out.index("</question>") < out.index("<previous_answer>") < out.index("<professor_facts>")
    # The answer is sanitized like any text in the prompt: it can't open or close a tag.
    assert "<b>" not in out and out.count("<previous_answer>") == 1
    assert _with_previous_answer(user, None) == user


def test_markdown_emphasis_is_removed_from_answers():
    from rag.chat_answer import _strip_datamark
    assert (_strip_datamark("The hardest is **CS5963 Topics** (4.92/5) and *CS4410*.")
            == "The hardest is CS5963 Topics (4.92/5) and CS4410.")
    assert _strip_datamark("5 * 3 = 15 [1]") == "5 * 3 = 15 [1]"


def test_cached_answers_are_logged_with_their_text(monkeypatch):
    # A follow-up to a cached answer reads that text back, so the cached row must hold it.
    from rag import chat_question
    cached = {"mode": "question", "answer": "Yes, students say his exams follow the homework [1].",
              "professor_slug": "john-rachlin"}
    monkeypatch.setattr(chat_question, "get_cached", lambda *a, **k: cached)
    _, seen = _run("is John Rachlin good?", None)
    (row,) = seen["logged"]
    assert row[3] == "ok_cached" and row[5] == cached["answer"]


def test_the_answer_model_reads_the_new_question_first():
    from rag.chat_question import answer_question
    assert answer_question("is Varma good? Follow-up: Does the class have quizzes?") == (
        'Does the class have quizzes? (This follows up on the earlier question "is Varma good?", '
        "which only says who or what it is about.)")
    assert answer_question("is Varma good?") == "is Varma good?"


def test_route_cleans_previous_like_the_question(client):
    # previous is joined into the question ask_log stores: a NUL or a lone surrogate in it
    # would fail that insert, and the row and any strike with it.
    c, seen = client
    c.post("/api/chat", data='{"q": "does he curve?", "previous": "is John\\u0000 Rachlin good?\\ud800"}',
           content_type="application/json", headers=_headers())
    assert "\x00" not in seen["previous"] and "\ud800" not in seen["previous"]
    seen["previous"].encode("utf-8")
    assert seen["previous"].startswith("is John Rachlin good?")


def test_a_follow_up_answer_is_not_cached_or_served_from_the_cache(monkeypatch):
    # It is written around what this account was told before: another account sending the
    # same joined question must not get it, nor this one an answer written for someone else.
    from rag import chat_question
    calls = []
    monkeypatch.setattr(chat_question, "get_cached", lambda *a, **k: calls.append("get"))
    monkeypatch.setattr(chat_question, "set_cached", lambda *a, **k: calls.append("set"))
    payload, seen = _run("any others?", RACHLIN, previous=PREV, logged_answer=TOLD)
    assert seen["generate_kw"] == {"previous_answer": TOLD} and payload["mode"] == "question"
    assert calls == []


def test_a_question_with_nothing_told_is_still_cached(monkeypatch):
    from rag import chat_question
    calls = []
    monkeypatch.setattr(chat_question, "get_cached", lambda *a, **k: calls.append("get"))
    monkeypatch.setattr(chat_question, "set_cached", lambda *a, **k: calls.append("set"))
    _run("is John Rachlin good?", None)
    assert calls == ["get", "set"]


# ── Review on #308 (second pass): what reads only the latest question ──

def test_own_words_is_the_latest_question_without_the_page_note():
    from rag.chat_question import own_words
    assert own_words("does he curve exams? (asked on the page for John Rachlin)") == "does he curve exams?"
    assert own_words("does he curve? Follow-up: are there quizzes?") == "are there quizzes?"
    assert own_words("a Follow-up: b Follow-up: c (asked on the page for X Y)") == "c"
    assert own_words("is John Rachlin good?") == "is John Rachlin good?"


def test_retrieval_searches_the_users_own_words():
    # plainto_tsquery ANDs every word: the page note or an earlier question emptied the
    # keyword search.
    _payload, seen = _run("does he curve exams?", RACHLIN)
    assert seen["searched"] == ["does he curve exams?"]
    _payload, seen = _run("are there quizzes in his class?", None, previous="does John Rachlin curve?")
    assert seen["gate"] == ["does John Rachlin curve? Follow-up: are there quizzes in his class?"]
    assert seen["searched"] == ["are there quizzes in his class?"]


def test_a_follow_up_to_a_ranking_is_not_read_as_the_ranking():
    _payload, seen = _run("is it worth taking?", None, previous="what's the hardest CS course?")
    assert seen["gate"] == ["what's the hardest CS course? Follow-up: is it worth taking?"]
    assert seen["listing"] == ["is it worth taking?"]


def test_the_answer_model_reads_the_latest_question_in_a_chain():
    from rag.chat_question import answer_question
    assert answer_question("is Varma good? Follow-up: does he curve? Follow-up: any quizzes?") == (
        'any quizzes? (This follows up on the earlier question "is Varma good? Follow-up: does '
        'he curve?", which only says who or what it is about.)')


def test_the_latest_ranking_word_in_a_chain_wins():
    from rag.chat_question import _rank_word
    q = ("best professor for CS3800 Follow-up: Who is the easiest professor for this course? "
         "Follow-up: who is the hardest professor for this course?")
    assert _rank_word(q) == ("difficulty", "desc")


def test_a_long_chain_keeps_its_first_question():
    from rag.chat_question import FOLLOW_UP_SEP
    chain = PREV + "".join(f"{FOLLOW_UP_SEP}what about the homework number {i}?" for i in range(12))
    asked = with_previous("does he curve exams?", chain, _mentions)
    assert asked == f"{PREV}{FOLLOW_UP_SEP}does he curve exams?"


def test_notes_read_only_the_new_question():
    from rag.chat_answer import DEMEANOR_NOTE, _with_demeanor_note, _with_topic_note, build_user_message
    from rag.chat_question import answer_question
    prof = {"kind": "professor", "name": "Olin Guha"}
    quizzes = [{"body": "weekly quizzes every friday", "source": "rmp"}]
    shown = answer_question("does he curve? Follow-up: are there quizzes?")
    user = build_user_message(shown, prof, quizzes)
    assert _with_topic_note(user, shown, [{"facts": prof, "comments": quizzes}]) == user
    shown = answer_question("is she scary? Follow-up: how are the exams?")
    user = build_user_message(shown, prof, [])
    assert DEMEANOR_NOTE not in _with_demeanor_note(user, shown, [{"facts": prof}])
