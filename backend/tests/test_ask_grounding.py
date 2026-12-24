"""Answers stay on what the reviews say: a yes/no about a topic no review mentions is told
"Reviews don't say" (chat_answer.topic_note); a professor is called what their reviews call
them (review_pronoun); a question about demeanor also searches for reviews about how the
professor treats students (chat_retrieve.fetch_evidence focus)."""
import pytest

from rag import chat_retrieve
from rag.chat_answer import build_user_message, generate, review_pronoun, topic_note

PROF = {"kind": "professor", "name": "John Rachlin"}


def _c(body, source="rmp"):
    return {"source": source, "body": body}


# --- topic_note ---

def test_no_review_mentions_the_curve():
    note = topic_note("does rachlin curve exams?", [_c("Exams reuse the examples he solves.")])
    assert note and "curve" in note and "Reviews don't say" in note


def test_a_review_that_mentions_the_curve_gets_no_note():
    assert topic_note("does rachlin curve exams?", [_c("No curve, but the exams are fair.")]) is None
    assert topic_note("is the final curved", [_c("The final was curved a lot.")]) is None


@pytest.mark.parametrize("q", ["is attendance mandatory?", "does she take attendance",
                               "are there quizzes?", "is there extra credit", "do we need the textbook"])
def test_other_topics(q):
    assert topic_note(q, [_c("Lectures were great.")]) is not None


def test_questions_about_no_listed_topic_get_no_note():
    assert topic_note("is John Rachlin good?", [_c("Lectures were great.")]) is None


# --- review_pronoun ---

def test_pronoun_from_reviews():
    assert review_pronoun([_c("She makes concepts easy. Her exams are fair."), _c("I loved her.")]) == "she"
    assert review_pronoun([_c("He is great and his notes help."), _c("Take him.")]) == "he"


def test_pronoun_unclear_or_reddit_only():
    assert review_pronoun([_c("Great lectures.")]) is None
    assert review_pronoun([_c("She is great"), _c("He is great")]) is None
    # Reddit posts often talk about several people, so only reviews count.
    assert review_pronoun([_c("She is great, her class is fun", source="reddit")]) is None


def test_the_pronoun_is_in_the_professor_facts():
    seen = {}

    class Adapter:
        def synthesize(self, system, user, max_tokens=250):
            seen["user"] = user
            return {"text": "ANSWER: Students say she explains well [1].", "tokens_used": 5}

    comments = [_c("She explains everything well and her notes are great."), _c("Loved her class.")]
    generate("is Jude Mathews good?", {"facts": dict(PROF, name="Jude Mathews"), "comments": comments},
             Adapter(), cards=True)
    facts = seen["user"].split("<professor_facts>")[1].split("</professor_facts>")[0]
    assert "Pronoun in reviews: she" in facts


def test_generate_sends_the_topic_note():
    seen = {}

    class Adapter:
        def synthesize(self, system, user, max_tokens=250):
            seen["user"] = user
            return {"text": "ANSWER: Reviews don't say [1].", "tokens_used": 5}

    generate("does rachlin curve exams?", {"facts": PROF, "comments": [_c("Exams reuse examples.")]},
             Adapter(), cards=True)
    assert "None of the comments mention a curve" in seen["user"]
    assert seen["user"].index("</question>") < seen["user"].index("None of the comments")


def test_course_facts_get_no_pronoun_line():
    user = build_user_message("is it hard", {"kind": "course", "code": "CS3500", "name": "OOD"}, [])
    assert "Pronoun" not in user


# --- demeanor focus in retrieval ---

def test_a_demeanor_question_adds_an_any_word_search(monkeypatch):
    sqls = []

    def query_fn(sql, params=()):
        sqls.append((sql, params))
        return []

    chat_retrieve.fetch_evidence("oyindasola-oyelaran", None, "is Oyindasola Oyelaran scary?",
                                 None, query_fn)
    any_word = [p for s, p in sqls if "to_tsquery" in s and "plainto_tsquery" not in s]
    assert any_word and any("belittle" in str(p) for p in any_word)


def test_other_questions_search_as_before():
    sqls = []
    chat_retrieve.fetch_evidence("john-rachlin", None, "is John Rachlin good?", None,
                                 lambda sql, params=(): sqls.append(sql) or [])
    assert not [s for s in sqls if "to_tsquery" in s and "plainto_tsquery" not in s]


def test_fusion_takes_a_third_list():
    fused = chat_retrieve._rrf_fuse([(1, 0)], [(2, 0)], more=[(3, 0), (1, 0)])
    assert [i for i, _ in fused][0] == 1 and {i for i, _ in fused} == {1, 2, 3}


def test_a_review_label_names_its_course():
    from rag.chat_answer import _provenance
    assert _provenance({"source": "rmp", "course": "CS3700"}) == "(RateMyProfessor review, for CS3700)"
    assert _provenance({"source": "rmp"}) == "(RateMyProfessor review)"


def test_source_year():
    import datetime
    from rag.chat_question import source_year
    assert source_year(1700000000) == 2023
    assert source_year(datetime.datetime(2021, 5, 1)) == 2021 and source_year("2019-09-02") == 2019
    assert source_year(None) is None and source_year("soon") is None
