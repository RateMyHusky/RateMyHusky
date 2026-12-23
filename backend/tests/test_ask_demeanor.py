"""A question about what a professor is like as a person ("is she scary?") gets an instruction
right after the question: no Yes/No, both sides, harsh comments kept (chat_answer.DEMEANOR_NOTE)."""
import pytest

from rag.chat_answer import DEMEANOR_NOTE, _with_demeanor_note, asks_about_demeanor, build_user_message, generate

PROF = {"kind": "professor", "name": "Oyindasola Oyelaran"}


@pytest.mark.parametrize("q", [
    "is Oyindasola Oyelaran scary?", "is Walter Schnyder mean?", "is John Rachlin nice?",
    "Is she intimidating", "is he rude to students", "is she really mean", "is he approachable?",
    "does she belittle people who ask questions", "is he so mean in office hours",
    "is he mean on exams", "is he mean to students", "is she really nice",
    # Third review on #308: "transfer" isn't "trans", and a thing earlier in the question
    # doesn't hide a trait said of the professor later.
    "is he mean to transfer students?", "is he a scary professor?",
    "is the class scary, or is he just scary?",
])
def test_demeanor_questions(q):
    assert asks_about_demeanor(q)


@pytest.mark.parametrize("q", [
    "is John Rachlin good?", "what does a B+ mean for my GPA", "what is the mean grade in CS3500",
    "how are the exams?", "does he curve?", "is the class hard", "what does she mean by shells",
    "what kind of exams does she give", "is the class chill", "is he a harsh grader",
    # Review on #308: exam statistics, everyday words, and how someone treats a group.
    "what's the mean on his midterms?", "the exam mean was 60, is that normal?",
    "I'm scared of the final, how hard is it?", "would be nice to know if he curves",
    "is he mean to women?", "is the exam nice",
    # Third review on #308: the exam, class or workload is the subject, not the professor.
    "are the exams scary?", "are his exams scary?", "is the midterm terrifying?",
    "is his class beginner-friendly?", "is the workload mean?",
    "does he give a rude amount of homework", "is he mean to trans students?",
    "is he mean to transgender students",
])
def test_other_questions(q):
    assert not asks_about_demeanor(q)


def test_note_goes_right_after_the_question_for_a_professor():
    user = build_user_message("is she scary?", PROF, [])
    out = _with_demeanor_note(user, "is she scary?", [{"facts": PROF}])
    assert out.count("<note>") == 1
    assert out.index("</question>") < out.index("<note>") < out.index("<professor_facts>")


def test_no_note_for_a_course_or_another_question():
    course = {"kind": "course", "code": "CS3500", "name": "OOD"}
    user = build_user_message("is it scary?", course, [])
    assert _with_demeanor_note(user, "is it scary?", [{"facts": course}]) == user
    user = build_user_message("how are the exams?", PROF, [])
    assert _with_demeanor_note(user, "how are the exams?", [{"facts": PROF}]) == user


def test_generate_sends_the_note_to_the_model():
    seen = {}

    class Adapter:
        def synthesize(self, system, user, max_tokens=250):
            seen["user"] = user
            return {"text": "ANSWER: Students are split [1].", "tokens_used": 10}

    comments = [{"source": "rmp", "body": "Can seem intimidating but is approachable."}]
    generate("is Oyindasola Oyelaran scary?", {"facts": PROF, "comments": comments}, Adapter(),
             cards=True)
    assert DEMEANOR_NOTE in seen["user"]
    generate("how are the exams?", {"facts": PROF, "comments": comments}, Adapter(), cards=True)
    assert DEMEANOR_NOTE not in seen["user"]
