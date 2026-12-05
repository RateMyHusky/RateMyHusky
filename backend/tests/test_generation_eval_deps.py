import os, sys, types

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
