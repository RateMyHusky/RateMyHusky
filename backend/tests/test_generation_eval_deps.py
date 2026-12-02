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
