"""The live classifier eval (rag/eval/routing_eval.py), offline: kept replies and a fake
adapter stand in for Groq, so nothing here calls it."""
from rag.eval import routing_eval as re_
from tests.name_catalog_fixture import CAT


def test_scores_kept_runs_and_counts_a_name_the_classifier_left_out():
    items = [{"q": "is Olin Guha good for CS3500", "route": ["professor_info", "course_info"],
              "names": ["slug:olin-guha", "code:CS3500"]},
             {"q": "what are the easiest English courses", "route": ["course_search"], "names": []}]
    ok = {"ok": True, "status": "ok", "tool": "professor_info", "courses": [],
          "professors": ["Olin Guha"], "tokens_used": 1000}
    replies = {"current": {items[0]["q"]: ok,
                           items[1]["q"]: {"ok": True, "tool": "course_search", "tokens_used": 900}},
               "half-done": {items[0]["q"]: dict(ok, courses=["CS3500"])}}
    summary = re_.score(items, replies, CAT)
    assert set(summary) == {"current"}        # half-done has no reply to every question
    s = summary["current"]["stats"]
    assert (s["route_right"], s["listed"], s["left_out"], s["tokens"]) == (2, 1, 1, 1900)
    # The classifier left CS3500 out, but its exact code in the question still finds it.
    assert summary["current"]["found_both"]["nothing"] == 0


def test_a_live_run_keeps_replies_and_retries_a_gate_error_once():
    calls, saved = [], []

    class _Adapter:
        def classify(self, q):
            calls.append(q)
            if len(calls) == 1:
                return {"error": True}
            return {"on_topic": True, "tool": "course_search", "professors": [], "courses": []}
    items = [{"q": "hardest CS class", "route": ["course_search"], "names": []},
             {"q": "easiest Math classes", "route": ["course_search"], "names": []}]
    replies = {"current": {"easiest Math classes": {"ok": True}}}
    re_.run_live(items, "current", replies, adapter_for=lambda: _Adapter(),
                 sleep=lambda s: None, save=saved.append)
    assert calls == ["hardest CS class", "hardest CS class"]   # a kept reply isn't asked again
    assert replies["current"]["hardest CS class"]["tool"] == "course_search" and saved


def test_the_committed_set_is_well_formed():
    from rag.chat_question import TOOL_KINDS
    items = re_.load_set()
    assert len(items) >= 50 and len({i["q"].lower() for i in items}) == len(items)
    routes = set(TOOL_KINDS) | {"none", "site_help_llm", "off_topic", "injection_blocked"}
    for i in items:
        assert i["route"] and set(i["route"]) <= routes, i
        for label in i["names"]:
            for alt in label.split("|"):
                kind, _, value = alt.partition(":")
                assert kind in {"slug", "code", "surname", "title"} and value, i
