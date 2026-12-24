"""Rankings: undergrad courses unless the question asks about grad ones, and every row carries
its score and rating count so the widget can show the list itself."""
from rag.chat_retrieve import asks_for_grad, rank_courses_by_metric

ROWS = [{"code": "CS4410", "name": "Compilers", "department": "CS", "r_avg": 4.0, "d_avg": 4.89, "n": 63},
        {"code": "CS6410", "name": "Compilers", "department": "CS", "r_avg": 4.1, "d_avg": 4.83, "n": 64},
        {"code": "CS3800", "name": "Theory of Computation", "department": "CS", "r_avg": 3.9, "d_avg": 4.26, "n": 120}]


def _q(sql, params=()):
    return ROWS


def test_undergrad_only_by_default():
    codes = [c["code"] for c in rank_courses_by_metric("CS", "difficulty", "desc", _q)]
    assert codes == ["CS4410", "CS3800"]


def test_grad_courses_when_asked():
    codes = [c["code"] for c in rank_courses_by_metric("CS", "difficulty", "desc", _q, grad=True)]
    assert "CS6410" in codes


def test_asks_for_grad():
    assert asks_for_grad("hardest grad CS course") and asks_for_grad("best masters classes in CS")
    assert asks_for_grad("easiest graduate course") and asks_for_grad("PhD level CS courses")
    assert not asks_for_grad("What's the hardest CS course?") and not asks_for_grad("is grading tough")


def test_the_ranking_payload_has_scores_and_counts():
    from rag import chat_question
    from tests.test_ask_page import _run  # noqa: F401  (loads the shared fakes' imports)
    import types
    sent = {}
    block = {"kind": "course_ranking", "subject": "CS", "metric": "difficulty", "direction": "desc",
             "entity_key": "rank:CS:difficulty",
             "courses": [{"code": "CS4410", "name": "Compilers", "department": "CS", "value": 4.89, "responses": 63}]}
    deps = types.SimpleNamespace(
        num_keys=3, query_one_fn=lambda sql, params=None: {"c": 0}, cache_get_fn=lambda k: None,
        cache_set_fn=lambda k, v: None, usage_alert_fn=lambda: None,
        generate_course_ranking_fn=lambda *a: {"text": "CS4410 Compilers is rated hardest.", "tokens_used": 9},
        conduct_check_fn=lambda a: {"conduct_claim": False, "error": False, "tokens_used": 0})
    payload, status = chat_question._handle_course_ranking("hardest cs", block, deps,
                                                           lambda *a, **k: sent.setdefault("log", a), 0)
    assert status == 200
    assert payload["courses"][0] == {"code": "CS4410", "name": "Compilers", "department": "CS",
                                     "rating": None, "value": 4.89, "ratings": 63}
    assert payload["metric"] == "difficulty" and payload["direction"] == "desc"
