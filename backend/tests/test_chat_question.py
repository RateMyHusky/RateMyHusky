import os
import pytest

_JWT_SECRET = "test-secret"

@pytest.fixture
def q_client(monkeypatch):
    os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")
    os.environ.setdefault("JWT_SECRET", _JWT_SECRET)
    import server
    monkeypatch.setattr(server, "_get_pool",
        lambda: (_ for _ in ()).throw(AssertionError("no DB in test")), raising=False)
    return server.app.test_client()

def _auth_headers():
    """A valid Bearer token for the account-gated question path (signed with the test secret)."""
    import time
    import jwt as pyjwt
    token = pyjwt.encode({"sub": "user-123", "email": "t@northeastern.edu",
                           "iss": "ratemyhusky", "aud": "ratemyhusky-web",
                           "exp": int(time.time()) + 3600}, _JWT_SECRET, algorithm="HS256")
    return {"Origin": "http://localhost:5173", "Authorization": "Bearer " + token}

def test_chat_question_returns_answer(monkeypatch, q_client):
    import server
    seen = {}
    def _fake(q, session_token, deps):
        seen["session_token"] = session_token  # capture what the route passed through
        return {"mode": "question", "answer": "Guha is fair.", "disclaimer": "AI-generated."}, 200
    monkeypatch.setattr(server, "handle_question", _fake)
    resp = q_client.post("/api/chat", json={"q": "is Guha hard"}, headers=_auth_headers())
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["mode"] == "question"
    assert "answer" in data and "disclaimer" in data
    # the route must key on the VERIFIED jwt 'sub', not a client header
    assert seen["session_token"] == "user-123"

def test_chat_question_requires_account(q_client):
    # account-gated: no Authorization token -> 401, orchestrator never reached
    resp = q_client.post("/api/chat", json={"q": "is Guha hard"},
                        headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 401

def test_chat_question_rejects_invalid_token(q_client):
    resp = q_client.post("/api/chat", json={"q": "is Guha hard"},
                        headers={"Origin": "http://localhost:5173", "Authorization": "Bearer not.a.jwt"})
    assert resp.status_code == 401

def test_chat_question_over_get_is_refused(q_client):
    # Questions must not travel in the query string (it lands in access logs).
    resp = q_client.get("/api/chat?q=is+Guha+hard&mode=question", headers=_auth_headers())
    assert resp.status_code == 405

def test_ask_log_purge_runs_at_most_hourly(monkeypatch):
    import server
    monkeypatch.setitem(server._ask_log_purge, "last", 0.0)
    monkeypatch.setitem(server._ask_log_ip_cleared, "done", False)
    calls = []
    write = lambda sql, params: calls.append((sql, params))
    server.purge_old_ask_log(write, now=10_000)
    server.purge_old_ask_log(write, now=10_000 + 60)
    assert len(calls) == 4          # one run: old-row delete, unlink, model-call clear, ip_hash clear
    # Postgres has no DELETE/UPDATE ... LIMIT; each batch has to come from a subquery.
    # Rows written under the old 30-day deletion promise are still deleted.
    sql, params = calls[0]
    assert sql.startswith("DELETE FROM ask_log WHERE id IN (SELECT id FROM ask_log")
    assert "created_at < %s::timestamptz" in sql
    assert params == (server.ASK_LOG_KEEP_FROM, server.ASK_LOG_IDENTITY_DAYS, server.ASK_LOG_PURGE_BATCH)
    # Later rows are kept: their account id goes at 30 days...
    sql, params = calls[1]
    assert sql.startswith("UPDATE ask_log SET session_token = NULL WHERE id IN (SELECT id FROM ask_log")
    assert "session_token IS NOT NULL" in sql and "created_at >= %s::timestamptz" in sql
    assert params == (server.ASK_LOG_KEEP_FROM, server.ASK_LOG_IDENTITY_DAYS, server.ASK_LOG_PURGE_BATCH)
    # ...and their model calls at 180.
    sql, params = calls[2]
    assert sql.startswith("UPDATE ask_log SET llm_calls = NULL WHERE id IN (SELECT id FROM ask_log")
    assert "llm_calls IS NOT NULL" in sql
    assert params == (server.ASK_LOG_CALLS_DAYS, server.ASK_LOG_PURGE_BATCH) and server.ASK_LOG_CALLS_DAYS == 180
    # Rows from before Ask stopped storing IPs lose their hash.
    assert calls[3][0] == "UPDATE ask_log SET ip_hash = NULL WHERE ip_hash IS NOT NULL"
    # The next hour skips the ip_hash clear: it already committed.
    server.purge_old_ask_log(write, now=10_000 + server.ASK_LOG_PURGE_EVERY + 1)
    assert len(calls) == 7 and calls[5][0].startswith("UPDATE ask_log SET session_token = NULL")


def test_ask_log_keep_from_matches_privacy_effective_date():
    """Rows before ASK_LOG_KEEP_FROM are deleted at 30 days because the policy in force
    when they were written said so; the cutoff has to be the policy's own date."""
    import datetime, pathlib, re
    import server
    page = (pathlib.Path(__file__).resolve().parents[2] / "frontend/src/pages/Privacy.tsx").read_text()
    effective = re.search(r"Effective (\w+ \d+, \d{4})", page).group(1)
    assert datetime.datetime.strptime(effective, "%B %d, %Y").date().isoformat() == server.ASK_LOG_KEEP_FROM


def test_ask_log_ip_clear_retries_until_it_commits(monkeypatch):
    import server
    monkeypatch.setitem(server._ask_log_ip_cleared, "done", False)
    calls = []
    def failing(sql, params):
        calls.append(sql)
        return False                # what _chat_write returns for a dropped write
    server.anonymize_old_ask_log(failing)
    server.anonymize_old_ask_log(failing)
    assert sum(s.startswith("UPDATE ask_log SET ip_hash") for s in calls) == 2
    assert server._ask_log_ip_cleared["done"] is False


def test_page_view_purge_deletes_a_bounded_batch_past_retention():
    import server
    calls = []
    server.delete_old_page_views(lambda sql, params: calls.append((sql, params)))
    sql, params = calls[0]
    assert sql.startswith("DELETE FROM page_views WHERE id IN (SELECT id FROM page_views WHERE viewed_at < now()")
    assert params == (server.PAGE_VIEW_RETENTION_DAYS, server.ASK_LOG_PURGE_BATCH)
    assert server.PAGE_VIEW_RETENTION_DAYS == 180


def test_hourly_job_purges_page_views_too(monkeypatch):
    import server
    ran = []
    monkeypatch.setattr(server, "anonymize_old_ask_log", lambda: ran.append("ask_log"))
    monkeypatch.setattr(server, "delete_old_page_views", lambda: ran.append("page_views"))
    monkeypatch.setattr(server, "delete_old_session_revocations", lambda: ran.append("sign_outs"))
    monkeypatch.setattr(server._revocations, "write_held", lambda write: ran.append("held"))
    # a failed ask_log write must not leave the shared connection aborted for the next one
    monkeypatch.setattr(server, "get_db", lambda: type("C", (), {"rollback": lambda self: ran.append("rollback")})())
    server._purge_ask_log_job()
    assert ran == ["ask_log", "rollback", "page_views", "rollback", "sign_outs", "rollback", "held"]


def test_hourly_job_purges_page_views_when_the_rollback_fails(monkeypatch):
    import psycopg2
    import server
    ran = []
    monkeypatch.setattr(server, "anonymize_old_ask_log", lambda: None)
    monkeypatch.setattr(server, "delete_old_page_views", lambda: ran.append("page_views"))
    monkeypatch.setattr(server, "delete_old_session_revocations", lambda: ran.append("sign_outs"))
    monkeypatch.setattr(server._revocations, "write_held", lambda write: ran.append("held"))

    def broken(self):   # a dead socket that isn't marked closed
        raise psycopg2.InterfaceError("connection already closed")
    monkeypatch.setattr(server, "get_db", lambda: type("C", (), {"rollback": broken})())
    monkeypatch.setattr(server, "_discard_db_conn", lambda: ran.append("discarded"))
    with server.app.app_context():
        server._purge_ask_log_job()
    assert ran == ["discarded", "page_views", "discarded", "sign_outs", "discarded", "held"]


def test_ask_log_purge_starts_off_the_request_thread_on_railway(monkeypatch):
    import types
    import server
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)
    started = []
    monkeypatch.setattr(server, "Thread", lambda target, daemon: types.SimpleNamespace(
        start=lambda: started.append(target)))
    monkeypatch.setitem(server._ask_log_purge, "last", 0.0)
    with server.app.test_request_context("/api/stats"):
        server.purge_ask_log_in_background()
        assert started == []        # off Railway: never
        monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")
        server.purge_ask_log_in_background()
        server.purge_ask_log_in_background()   # claimed by the first: no second thread
    assert started == [server._purge_ask_log_job]


def _mentions_on(professors=(), courses=()):
    """deps.mentions_fn on a catalog of these rows, as the server's runs on the real one."""
    from rag.name_catalog import build_catalog
    from rag.name_resolver import find_mentions
    cat = build_catalog(list(professors), list(courses), ())
    return lambda q, names: find_mentions(q, names, cat)


_LEES = [{"slug": "ann-lee", "name": "Ann Lee", "department": "Khoury"},
         {"slug": "bo-lee", "name": "Bo Lee", "department": "Physics"}]


def _disambiguation_deps(**over):
    import types
    base = dict(
        num_keys=1,
        log_fn=lambda sql, params: None,
        query_one_fn=lambda sql, params=(): None,
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": ["Lee"],
                           "professor_or_course": "Lee", "message": None},
        mentions_fn=_mentions_on(_LEES),
        retrieve_fn=lambda q: {},
    )
    base.update(over)
    return types.SimpleNamespace(**base)


def test_disambiguation_payload_names_the_ambiguous_hint():
    from rag.chat_question import handle_question
    payload, code = handle_question("is Lee hard", "user-123", _disambiguation_deps())
    assert code == 200 and payload["mode"] == "disambiguation"
    assert payload["ambiguous"] == "Lee"
    assert [m["pick"] for m in payload["matches"]] == ["Ann Lee", "Bo Lee"]
    assert all(m["pick"] == m["name"] for m in payload["matches"])


def test_course_disambiguation_payload_picks_the_course_code():
    from rag.chat_question import handle_question
    deps = _disambiguation_deps(
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": ["Data Science"],
                           "professor_or_course": "Data Science", "message": None},
        cache_get_fn=lambda key: None,
        mentions_fn=_mentions_on(courses=[{"code": "DS2000", "name": "Intro to Data Science"},
                                          {"code": "DS3000", "name": "Foundations of Data Science"}]),
        num_keys=1)
    payload, code = handle_question("is data science hard", "user-123", deps)
    assert code == 200 and payload["mode"] == "disambiguation"
    assert payload["ambiguous"] == "Data Science"
    assert [m["pick"] for m in payload["matches"]] == ["DS2000", "DS3000"]


def test_site_help_llm_returns_menu_logged_as_site_help():
    from rag.chat_question import handle_question
    logged = []
    deps = _disambiguation_deps(
        log_fn=lambda sql, params: logged.append(params),
        query_one_fn=lambda sql, params=(): {"c": 0},
        gate_fn=lambda q: {"ok": False, "status": "site_help_llm", "professors_or_courses": [],
                           "professor_or_course": None, "message": None,
                           "classified": True, "tokens_used": 350})
    payload, code = handle_question("what does this thing do", "user-123", deps)
    assert code == 200
    assert payload["mode"] == "site_help" and payload["id"] == "menu"
    # log_ask params: (query, mode, slug, result_status, ..., flagged)
    assert logged[-1][1] == "site_help"
    assert logged[-1][3] == "site_help_llm"
    assert logged[-1][6] == 350        # the classifier call is metered
    assert logged[-1][-1] is False


def test_server_wires_the_conduct_check(monkeypatch, q_client):
    import server
    seen = {}
    def _capture(q, session_token, deps):
        seen["deps"] = deps
        return {"mode": "question", "answer": "x", "disclaimer": "y"}, 200
    monkeypatch.setattr(server, "handle_question", _capture)
    resp = q_client.post("/api/chat", json={"q": "is Guha hard"}, headers=_auth_headers())
    assert resp.status_code == 200
    assert seen["deps"].conduct_check_fn == server._chat_adapter.check_conduct


@pytest.mark.parametrize("raw, on", [
    (None, True), ("true", True), (" TRUE ", True), ("1", True), ("on", True), ("yes", True),
    ("false", False), ("0", False), ("off", False), ("no", False),
    ("disable", False), ("", False), ("ture", False),
])
def test_chat_enabled_parses_only_known_values(raw, on):
    import server
    assert server._chat_enabled(raw) is on


# ── Professors who share a name ──────────────────────────────────────────────────────────
# A pick has to reach the professor it names, and each button has to say which one it is.

def _same_name_deps(matches, hint="Wei Li", query_one_fn=None, **over):
    """matches: the catalog's professors."""
    return _disambiguation_deps(
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": [hint],
                           "professor_or_course": hint, "message": None},
        mentions_fn=_mentions_on(matches),
        query_one_fn=query_one_fn or (lambda sql, params=(): None),
        **over)


def _wei(slug, department="Khoury", name_key="wei li", reviews=10):
    return {"slug": slug, "name": "Wei Li", "name_key": name_key, "department": department,
            "total_reviews": reviews}


def test_a_full_name_two_professors_share_is_disambiguated():
    from rag.chat_question import handle_question
    deps = _same_name_deps([_wei("wei-li", "Biology"), _wei("wei-li-2", "Khoury")])
    payload, code = handle_question("is Wei Li hard", "user-123", deps)
    assert code == 200 and payload["mode"] == "disambiguation"
    assert [m["slug"] for m in payload["matches"]] == ["wei-li", "wei-li-2"]
    assert [m["detail"] for m in payload["matches"]] == ["Biology", "Khoury"]
    assert "Wei Li (Biology)" in payload["message"] and "Wei Li (Khoury)" in payload["message"]


def test_same_name_same_department_falls_back_to_the_main_course():
    from rag.chat_question import handle_question
    courses = {"wei li": {"code": "CS2500"}, "wei li 2": {"code": "CS3500"}}
    deps = _same_name_deps(
        [_wei("wei-li", name_key="wei li"), _wei("wei-li-2", name_key="wei li 2")],
        query_one_fn=lambda sql, params=(): courses.get(params[0]) if "rmp_reviews" in sql else None)
    payload, _ = handle_question("is Wei Li hard", "user-123", deps)
    assert [m["detail"] for m in payload["matches"]] == ["teaches CS2500", "teaches CS3500"]


def test_same_name_tells_them_apart_by_middle_name_first():
    from rag.chat_question import handle_question
    deps = _same_name_deps([_wei("wei-li", "Khoury", "wei xiao li"), _wei("wei-li-2", "Biology", "wei li")])
    payload, _ = handle_question("is Wei Li hard", "user-123", deps)
    # Only one has a middle name, so it can't separate them alone: department does.
    assert [m["detail"] for m in payload["matches"]] == ["Khoury", "Biology"]
    deps = _same_name_deps([_wei("wei-li", "Khoury", "wei xiao li"), _wei("wei-li-2", "Khoury", "wei ming li")])
    payload, _ = handle_question("is Wei Li hard", "user-123", deps)
    assert [m["detail"] for m in payload["matches"]] == ["middle name Xiao", "middle name Ming"]


def test_same_name_with_nothing_else_apart_says_how_many_reviews():
    from rag.chat_question import handle_question
    deps = _same_name_deps([_wei("wei-li", reviews=12), _wei("wei-li-2", reviews=3)])
    payload, _ = handle_question("is Wei Li hard", "user-123", deps)
    assert [m["detail"] for m in payload["matches"]] == ["Khoury, 12 reviews", "Khoury, 3 reviews"]


def test_different_names_get_no_detail():
    from rag.chat_question import handle_question
    payload, _ = handle_question("is Lee hard", "user-123", _disambiguation_deps())
    assert all("detail" not in m for m in payload["matches"])


def _catalog_query_one(sql, params=()):
    return {"c": 0}


def _answering_deps(matches, retrieved, cache_keys, hints=None):
    """retrieved: the slug of each professor a block is built for."""
    def entity_block_fn(q, entity, corrected_from=None):
        retrieved.append(entity.id)
        return {"professor_slug": entity.id, "entity_key": entity.id,
                "facts": {}, "comments": [], "comment_count": 0}
    hints = hints or ["Wei Li"]
    deps = _same_name_deps(
        matches,
        query_one_fn=_catalog_query_one,
        cache_get_fn=lambda key: cache_keys.append(key),
        entity_block_fn=entity_block_fn,
        keyword_search_fn=lambda q: {"comments": [], "professors": []})
    deps.gate_fn = lambda q: {"ok": True, "status": "ok", "professors_or_courses": hints,
                              "professor_or_course": hints[0], "message": None}
    return deps


def _ask(monkeypatch, deps, q="is Wei Li hard", **kw):
    from rag import chat_question
    monkeypatch.setattr(chat_question, "global_budget_hit", lambda *a, **k: False)
    return chat_question.handle_question(q, "user-123", deps, **kw)


def test_a_picked_slug_answers_about_that_professor(monkeypatch):
    from rag.chat_cache import cache_key
    retrieved, keys = [], []
    deps = _answering_deps([_wei("wei-li", "Biology"), _wei("wei-li-2", "Khoury")], retrieved, keys)
    payload, _ = _ask(monkeypatch, deps, professor_slugs=["wei-li-2"])
    assert payload["mode"] != "disambiguation"
    assert retrieved == ["wei-li-2"]
    # The cache is keyed on the professor, so the two Wei Lis never share an answer.
    assert keys == [cache_key("is Wei Li hard", ["professor:wei-li-2"])]


def test_a_pick_works_among_many_similar_names(monkeypatch):
    # Wei Lin, Wei Linu...: a name search would rank these with Wei Li.
    crowd = [{"slug": f"wei-lin-{i}", "name": f"Wei Lin{'u' * i}", "department": "X"} for i in range(8)]
    retrieved, keys = [], []
    deps = _answering_deps(crowd + [_wei("wei-li", "Biology"), _wei("wei-li-2", "Khoury")], retrieved, keys)
    payload, _ = _ask(monkeypatch, deps, professor_slugs=["wei-li-2"])
    assert payload["mode"] != "disambiguation" and retrieved == ["wei-li-2"]


def test_a_same_name_pair_past_the_top_six_is_still_disambiguated():
    from rag.chat_question import handle_question
    crowd = [{"slug": f"wei-lin-{i}", "name": f"Wei Lin{'u' * i}", "department": "X"} for i in range(8)]
    matches = crowd + [_wei("wei-li", "Biology"), _wei("wei-li-2", "Khoury")]
    deps = _same_name_deps(matches)
    payload, _ = handle_question("is Wei Li hard", "user-123", deps)
    assert payload["mode"] == "disambiguation"
    assert [m["slug"] for m in payload["matches"]] == ["wei-li", "wei-li-2"]


def test_an_exact_full_name_goes_to_that_professor_without_asking(monkeypatch):
    retrieved, keys = [], []
    smiths = [{"slug": "john-a-smith", "name": "John A. Smith", "name_key": "john a smith", "department": "Khoury"},
              {"slug": "john-b-smith", "name": "John B. Smith", "name_key": "john b smith", "department": "Khoury"}]
    deps = _answering_deps(smiths, retrieved, keys, hints=["John A. Smith"])
    payload, _ = _ask(monkeypatch, deps, q="is John A. Smith hard")
    assert payload["mode"] != "disambiguation" and retrieved == ["john-a-smith"]
    # Without the middle initial, both fit: ask.
    deps = _answering_deps(smiths, [], [], hints=["John Smith"])
    payload, _ = _ask(monkeypatch, deps, q="is John Smith hard")
    assert payload["mode"] == "disambiguation"


def test_two_picks_pin_both_names(monkeypatch):
    retrieved, keys = [], []
    people = [_wei("wei-li", "Biology"), _wei("wei-li-2", "Khoury"),
              {"slug": "bo-chen", "name": "Bo Chen", "department": "A"},
              {"slug": "bo-chen-2", "name": "Bo Chen", "department": "B"}]
    deps = _answering_deps(people, retrieved, keys, hints=["Wei Li", "Bo Chen"])
    payload, _ = _ask(monkeypatch, deps, q="compare Wei Li and Bo Chen",
                      professor_slugs=["wei-li-2", "bo-chen-2"])
    assert payload["mode"] != "disambiguation"
    assert retrieved == ["wei-li-2", "bo-chen-2"]


def test_a_picked_slug_that_fits_no_name_is_ignored():
    from rag.chat_question import handle_question
    deps = _same_name_deps([_wei("wei-li", "Biology"), _wei("wei-li-2", "Khoury"),
                            {"slug": "someone-else", "name": "Ann Lee"}],
                           query_one_fn=_catalog_query_one)
    payload, _ = handle_question("is Wei Li hard", "user-123", deps, professor_slugs=["someone-else"])
    assert payload["mode"] == "disambiguation"


def test_a_bare_surname_shared_by_same_name_professors_asks_to_pick():
    from rag.chat_question import handle_question
    deps = _same_name_deps([_wei("wei-li", "Biology"), _wei("wei-li-2", "Khoury")], hint="Li")
    payload, _ = handle_question("is Li hard", "user-123", deps)
    # The full name wouldn't help: they share it.
    assert payload["message"].endswith("Pick the one you mean.")
    payload, _ = handle_question("is Lee hard", "user-123", _disambiguation_deps())
    assert payload["message"].endswith("Ask again using the full name.")


def test_an_alias_name_key_is_not_a_middle_name():
    from rag.chat_question import match_details
    pair = [{"slug": "a", "name": "Virgiliu Pavlu", "name_key": "virgil pavlu", "department": "Khoury"},
            {"slug": "b", "name": "Virgiliu Pavlu", "name_key": "virgiliu ion pavlu", "department": "Math"}]
    assert match_details(pair, lambda sql, params=(): None) == ["Khoury", "Math"]


def test_the_main_course_counts_only_reviews_moderation_shows():
    from rag.chat_retrieve import primary_course_code
    seen = []
    primary_course_code("wei li", lambda sql, params=(): seen.append(sql), lambda alias: f" AND {alias}.ok")
    assert " AND rr.ok " in seen[0]


def test_chat_route_passes_a_picked_slug_through(monkeypatch, q_client):
    import server
    seen = []
    def _fake(q, session_token, deps, **kw):
        seen.append(kw)
        return {"mode": "question", "answer": "x", "disclaimer": "y"}, 200
    monkeypatch.setattr(server, "handle_question", _fake)
    server.limiter.reset()   # five more posts must not push later tests past 30/minute
    for body in ({"q": "is Wei Li hard", "skip_help": True, "professor_slugs": ["wei-li-2"]},
                 {"q": "is Wei Li hard", "professor_slugs": ["Not A Slug!", 7, "bo-chen"]},
                 {"q": "is Wei Li hard", "professor_slugs": ["a", "b", "c"]},
                 {"q": "is Wei Li hard", "professor_slugs": "wei-li-2"},
                 {"q": "is Wei Li hard"}):
        assert q_client.post("/api/chat", json=body, headers=_auth_headers()).status_code == 200
    assert seen == [{"professor_slugs": ["wei-li-2"]}, {"professor_slugs": ["bo-chen"]},
                    {"professor_slugs": ["a", "b"]}, {}, {}]
    server.limiter.reset()


# ── Names resolved on the catalog (rag.name_resolver) ────────────────────────────────────
# handle_question reads deps.mentions_fn(q, classifier_names) and builds each answered
# entity's block with deps.entity_block_fn(q, entity, corrected_from): no name search.

def _resolver_deps(classifier=(), catalog=None, **over):
    from rag.name_resolver import find_mentions
    from tests.name_catalog_fixture import CAT
    cat = CAT if catalog is None else catalog
    built = []

    def entity_block_fn(q, entity, corrected_from=None):
        built.append((entity.id, corrected_from))
        return {"professor_slug": entity.id if entity.kind == "professor" else None,
                "course_code": entity.id if entity.kind == "course" else None,
                "entity_key": entity.id, "facts": {}, "comments": [], "comment_count": 0}
    classifier = list(classifier)
    fns = dict(
        gate_fn=lambda q: {"ok": True, "status": "ok", "professors_or_courses": classifier,
                           "professor_or_course": classifier[0] if classifier else None,
                           "message": None},
        mentions_fn=lambda q, names: find_mentions(q, names, cat),
        entity_block_fn=entity_block_fn,
        retrieve_fn=lambda q: {},
        query_one_fn=lambda sql, params=(): {"c": 0},
        cache_get_fn=lambda key: None,
        keyword_search_fn=lambda q: {"comments": [], "professors": []})
    fns.update(over)
    deps = _disambiguation_deps(**fns)
    deps.built = built
    return deps


def test_a_title_and_surname_with_the_classifiers_full_name_answers_without_asking(monkeypatch):
    deps = _resolver_deps(["Olin Guha"])
    payload, _ = _ask(monkeypatch, deps, q="thoughts on prof guha and his exams")
    assert payload["mode"] != "disambiguation"
    assert deps.built == [("olin-guha", None)]


def test_compare_guha_and_a_shared_surname_asks_which_one():
    from rag.chat_question import handle_question
    deps = _resolver_deps(["Guha", "Lee"])
    payload, _ = handle_question("compare Prof Guha and Lee", "user-123", deps)
    assert payload["mode"] == "disambiguation" and payload["ambiguous"] == "Lee"
    assert {m["slug"] for m in payload["matches"]} == {"ann-lee", "jung-lee"}
    assert deps.built == []


def test_a_picked_slug_answers_about_that_one_and_keys_the_cache_on_it(monkeypatch):
    from rag.chat_cache import cache_key
    keys = []
    deps = _resolver_deps(["Lee"], cache_get_fn=lambda key: keys.append(key))
    payload, _ = _ask(monkeypatch, deps, q="is Lee hard", professor_slugs=["jung-lee"])
    assert payload["mode"] != "disambiguation"
    assert deps.built == [("jung-lee", None)]
    assert keys == [cache_key("is Lee hard", ["professor:jung-lee"])]


def test_no_names_and_no_listing_is_out_of_scope():
    from rag.chat_question import handle_question
    deps = _resolver_deps(mentions_fn=lambda q, names: [])
    payload, _ = handle_question("which professor is nicest", "user-123", deps)
    assert payload["mode"] == "out_of_scope" and deps.built == []


def test_an_unreadable_catalog_is_our_failure_not_a_question_that_names_no_one():
    from rag.chat_question import NAMES_ERROR, handle_question
    from rag.chat_throttle import UNCOUNTED_STATUSES
    logged = []

    def no_catalog(q, names):
        raise RuntimeError("Ask's name catalog is unavailable")
    deps = _resolver_deps(["Guha"], mentions_fn=no_catalog,
                          log_fn=lambda sql, params: logged.append(params))
    payload, code = handle_question("is Guha hard", "user-123", deps)
    assert code == 200 and payload["mode"] == "keyword" and "right now" in payload["banner"]
    assert logged[-1][3] == NAMES_ERROR and NAMES_ERROR in UNCOUNTED_STATUSES
    assert deps.built == []


def test_the_route_reports_a_missing_catalog_as_a_failure_not_as_no_names(monkeypatch, q_client):
    """/api/chat's mentions_fn raises when there is no catalog, which handle_question logs as
    names_error (the test above); passing None through would read as naming no one."""
    import server
    captured = {}

    def _capture(q, session_token, deps, **picks):
        captured["deps"] = deps
        return {"mode": "error", "message": "x"}, 200
    monkeypatch.setattr(server, "handle_question", _capture)
    monkeypatch.setattr(server, "CHAT_ENABLED", True)
    monkeypatch.setattr(server, "_ask_catalog", lambda: None)
    q_client.post("/api/chat", json={"q": "is Guha hard", "skip_help": True}, headers=_auth_headers())
    with pytest.raises(RuntimeError, match="catalog is unavailable"):
        captured["deps"].mentions_fn("is Guha hard", ["Guha"])


def test_a_failed_keyword_search_still_shows_the_banner():
    from rag.chat_question import NAMES_ERROR_BANNER, handle_question

    def no_catalog(q, names):
        raise RuntimeError("Ask's name catalog is unavailable")

    def db_down(q):
        raise RuntimeError("could not connect to server")
    deps = _resolver_deps(["Guha"], mentions_fn=no_catalog, keyword_search_fn=db_down)
    payload, code = handle_question("is Guha hard", "user-123", deps)
    # With no results the banner keeps its message but drops "Showing keyword results."
    want = NAMES_ERROR_BANNER.replace(" Showing keyword results.", " No matching comments found.")
    assert (code, payload["banner"], payload["comments"]) == (200, want, [])


def test_a_misspelled_name_answered_by_its_closest_match_says_what_was_typed(monkeypatch):
    deps = _resolver_deps(["Stavros Tripaksi"])
    _ask(monkeypatch, deps, q="is Stavros Tripaksi hard")
    assert deps.built == [("stavros-tripakis", "Stavros Tripaksi")]


def test_names_nobody_has_get_the_couldnt_find_reply():
    from rag.chat_question import handle_question
    deps = _resolver_deps(["Zzyzx Qwerty"])
    payload, _ = handle_question("is Zzyzx Qwerty hard", "user-123", deps)
    assert payload["mode"] == "out_of_scope" and "Couldn't find" in payload["banner"]
    assert "full name" in payload["banner"] and "not a nickname" in payload["banner"]


def test_an_alias_map_nickname_with_the_surname_gets_the_couldnt_find_reply():
    # prof_aliases.ALIAS_MAP has "bill goldman" -> William Goldman; Ask doesn't read it.
    from rag.chat_question import NOT_FOUND_BANNER, handle_question
    from rag.name_catalog import build_catalog
    cat = build_catalog([{"slug": "william-goldman", "name": "William Goldman"}], [])
    deps = _resolver_deps(["Bill Goldman"], catalog=cat)
    payload, _ = handle_question("is Bill Goldman good", "user-123", deps)
    want = NOT_FOUND_BANNER.replace(" Showing keyword results.", " No matching comments found.")
    assert (payload["mode"], payload["banner"]) == ("out_of_scope", want)
    assert deps.built == []


def test_a_course_title_several_courses_share_asks_by_code():
    from rag.chat_question import handle_question
    deps = _resolver_deps(["Discrete Structures"])
    payload, _ = handle_question("is Discrete Structures hard", "user-123", deps)
    assert payload["mode"] == "disambiguation"
    assert [m["pick"] for m in payload["matches"]] == ["CS1800", "CS5002"]
    assert payload["message"].endswith("Ask again using the course code.")


def _no_listing(q):
    raise AssertionError("a named professor wins over a listing or ranking")


@pytest.mark.parametrize("q", ["what database courses does Guha teach",
                               "which CS course did Guha call hardest"])
def test_a_named_professor_wins_over_a_topic_listing_or_ranking(monkeypatch, q):
    deps = _resolver_deps(["Guha"], retrieve_fn=_no_listing)
    _ask(monkeypatch, deps, q=q)
    assert deps.built == [("olin-guha", None)]


def test_no_classifier_call_once_the_day_has_no_20b_requests_left():
    """Past the pool's gpt-oss-20b requests every classifier call would 429, so the question
    gets the daily-limit reply without one, and isn't logged (it never reached the LLM)."""
    from rag.chat_question import handle_question
    from rag.chat_throttle import classifier_budget
    logged = []

    def query_one(sql, params=()):
        return {"c": classifier_budget(1) - 1} if "tokens_used > 0" in sql else {"c": 0}

    def gate(q):
        raise AssertionError("classifier called past the 20b budget")

    deps = _disambiguation_deps(log_fn=lambda sql, params: logged.append(params),
                                query_one_fn=query_one, gate_fn=gate)
    payload, code = handle_question("is guha hard", "user-123", deps)
    assert code == 200 and "Daily question limit" in payload["banner"]
    assert logged == []


def test_a_logged_question_releases_its_20b_reservation():
    """The reservation covers a question until its ask_log row counts its 20b requests."""
    from rag import chat_throttle
    from rag.chat_question import handle_question
    chat_throttle._reservations["classifier"].clear()
    logged = []
    deps = _disambiguation_deps(log_fn=lambda sql, params: logged.append(params))
    handle_question("is guha hard", "user-123", deps)
    assert logged and chat_throttle._reservations["classifier"] == []
