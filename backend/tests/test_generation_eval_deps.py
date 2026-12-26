import os, sys, time, types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "rag", "eval"))


def test_eval_retrieve_fn_matches_the_server(monkeypatch):
    """handle_question calls retrieve_fn(q) for a topic listing or course ranking; the eval's
    stand-in passes the question and its query function on, as server.py's does."""
    import run_generation_eval
    from rag import chat_retrieve

    seen = []
    query_fn = lambda *a: []
    monkeypatch.setattr(chat_retrieve, "retrieve",
                        lambda q, qf, *a, **kw: seen.append((q, qf)) or {})
    adapter = types.SimpleNamespace(check_conduct=lambda answer: {})
    deps = run_generation_eval.build_deps(query_fn, lambda *a: None, adapter, 1, [], {})

    deps.retrieve_fn("what database courses are there")

    assert seen == [("what database courses are there", query_fn)]


def test_eval_resolves_names_and_builds_blocks_like_the_server(monkeypatch):
    """The eval resolves names on the catalog it reads (rag.name_catalog.load_catalog) and
    builds each entity's block through moderation, as server.py does."""
    import moderation
    import run_generation_eval
    from rag import chat_retrieve

    seen = []
    monkeypatch.setattr(chat_retrieve, "entity_block",
                        lambda q, entity, *a, **kw: seen.append(
                            (q, entity.id, kw.get("corrected_from"), kw.get("rmp_mod"))) or {})
    rows = lambda sql, params=None: ([{"slug": "ann-lee", "name": "Ann Lee"}]
                                     if "professors_catalog" in sql else [])
    adapter = types.SimpleNamespace(check_conduct=lambda answer: {})
    deps = run_generation_eval.build_deps(rows, lambda *a: None, adapter, 1, [], {})

    [m] = deps.mentions_fn("is Ann Lee hard", [])
    assert m.ids == {"ann-lee"}
    deps.entity_block_fn("is Ann Lee hard", m.resolution.candidates[0], "Ann Leee")
    assert seen == [("is Ann Lee hard", "ann-lee", "Ann Leee", moderation.sql_filter)]


@pytest.mark.parametrize("q, names, want", [
    ("is Olin Guha hard", [], "olin-guha"),
    ("is Lee hard", ["Lee"], None),                 # Ask asks which Lee
    ("compare Guha and Lee", ["Guha", "Lee"], None),  # one name asks: the whole question does
    ("is cs3500 hard", [], None),                   # a course, no professor
    ("is cs3500 with Guha hard", ["Guha"], "olin-guha"),
    ("which prof is nicest", [], None),
])
def test_the_retrieval_evals_score_the_professor_ask_answers_about(q, names, want):
    from eval_common import ask_professor
    from tests.name_catalog_fixture import CAT
    assert ask_professor(q, names, CAT) == want


def test_ask_professor_finds_names_as_the_server_does():
    from eval_common import ask_professor
    from tests.name_catalog_fixture import CAT
    # The question's exact title asks which course whatever kind the classifier listed it
    # as, and one name asking stops the whole question.
    q = "is Discrete Structures with Olin Guha hard"
    assert ask_professor(q, ["Discrete Structures"], CAT) is None
    assert ask_professor(q, ["Discrete Structures"], CAT, tool=None) is None
    # An exact professor name wins over a course search.
    assert ask_professor("is Olin Guha hard", [], CAT, tool="course_search") == "olin-guha"
    assert ask_professor("hardest CS class", [], CAT, tool="course_search") is None


def test_eval_mentions_fn_takes_the_kinds_a_tool_passes():
    """handle_question calls mentions_fn(q, names, kinds) when the classifier picks a tool
    (chat_question.TOOL_KINDS); the eval must look names up the same way, not fail them."""
    import run_generation_eval
    rows = lambda sql, params=None: (
        [{"slug": "judith-hall", "name": "Judith Hall"}] if "professors_catalog" in sql
        else [{"code": "CS3500", "name": "Object-Oriented Design"}] if "course_catalog" in sql
        else [])
    adapter = types.SimpleNamespace(check_conduct=lambda answer: {})
    deps = run_generation_eval.build_deps(rows, lambda *a: None, adapter, 1, [], {})

    as_course = deps.mentions_fn("how hard is Hall", [("Hall", "course")], ("course",))
    assert not any(m.ids for m in as_course)        # no course is called Hall
    [m] = deps.mentions_fn("is Hall hard", [("Hall", "professor")], ("professor",))
    assert m.ids == {"judith-hall"}


def test_eval_course_facts_fn_matches_the_server(monkeypatch):
    import moderation
    import run_generation_eval
    from rag import chat_retrieve
    seen = []
    monkeypatch.setattr(chat_retrieve, "fetch_course_facts",
                        lambda code, q1, q, mod: seen.append((code, mod)) or {"code": code})
    adapter = types.SimpleNamespace(check_conduct=lambda answer: {})
    deps = run_generation_eval.build_deps(lambda *a: [], lambda *a: None, adapter, 1, [], {})
    assert deps.course_facts_fn("CS3500") == {"code": "CS3500"}
    assert seen == [("CS3500", moderation.sql_filter)]


def test_eval_deps_cover_everything_the_server_passes(monkeypatch):
    """A dep the server adds for handle_question and the eval lacks breaks the eval run (this
    is how course_facts_fn and mentions_fn's kinds went missing). Optional deps that
    handle_question reads with getattr are left out."""
    os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")
    import jwt as pyjwt
    import run_generation_eval
    import server
    from tests.name_catalog_fixture import CAT
    seen = {}

    def _capture(q, session_token, deps, **kw):
        seen["deps"] = deps
        return {"mode": "error", "message": "x"}, 200
    monkeypatch.setattr(server, "handle_question", _capture)
    monkeypatch.setattr(server, "_ask_catalog", lambda: CAT)
    token = pyjwt.encode({"sub": "u", "email": "t@northeastern.edu", "iss": "ratemyhusky",
                          "aud": "ratemyhusky-web",
                          "exp": time.time() + 3600}, os.environ["JWT_SECRET"], algorithm="HS256")
    server.app.test_client().post(
        "/api/chat", json={"q": "who teaches CS3500", "skip_help": True},
        headers={"Origin": "http://localhost:5173", "Authorization": "Bearer " + token})
    optional = {"rmp_mod", "usage_alert_fn", "llm_calls"}
    adapter = types.SimpleNamespace(check_conduct=lambda answer: {})
    eval_deps = run_generation_eval.build_deps(lambda *a: [], lambda *a: None, adapter, 1, [], {})
    missing = set(vars(seen["deps"])) - optional - set(vars(eval_deps))
    assert not missing, f"run_generation_eval.build_deps lacks {sorted(missing)}"
