import os, sys, types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "rag", "eval"))


def test_eval_retrieve_fn_matches_the_server(monkeypatch):
    """handle_question calls retrieve_fn(q, hint, pinned_slug) for a name pinned to one
    professor; the eval's stand-in must take it and pass it on, and filter reviews through
    moderation the way server.py's does."""
    import moderation
    import run_generation_eval
    from rag import chat_retrieve

    seen = []
    monkeypatch.setattr(chat_retrieve, "retrieve",
                        lambda q, hint, *a, **kw: seen.append(
                            (q, hint, kw.get("pinned_slug"), kw.get("rmp_mod"))) or {})
    adapter = types.SimpleNamespace(check_conduct=lambda answer: {})
    deps = run_generation_eval.build_deps(lambda *a: [], lambda *a: None, lambda *a, **k: [],
                                          adapter, 1, [], {})

    deps.retrieve_fn("is Ann Lee hard", "Ann Lee", "ann-lee")
    deps.retrieve_fn("is Guha hard", "Guha")

    assert seen == [("is Ann Lee hard", "Ann Lee", "ann-lee", moderation.sql_filter),
                    ("is Guha hard", "Guha", None, moderation.sql_filter)]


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
    deps = run_generation_eval.build_deps(rows, lambda *a: None, lambda *a, **k: [],
                                          adapter, 1, [], {})

    [m] = deps.mentions_fn("is Ann Lee hard", [])
    assert m.ids == {"ann-lee"}
    deps.entity_block_fn("is Ann Lee hard", m.resolution.candidates[0], "Ann Leee")
    assert seen == [("is Ann Lee hard", "ann-lee", "Ann Leee", moderation.sql_filter)]
