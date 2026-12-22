"""Ask retrieval SQL against pgvector and PostgreSQL full-text search."""

from rag import chat_retrieve, chat_search
from tests.pg.pgutil import query_fn, truncate

ALICE = "Alice Smith holds great office hours every week and explains recursion clearly."
MIDTERM = "The midterm curve in her class was generous this semester, people said."


def seed_evidence(conn):
    truncate(conn, "evidence")
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO evidence (source, source_ref, professor_slug, course_code, body, body_tsv, body_sha, flagged) "
            "VALUES ('rmp', '1', 'alice-smith', '', %s, to_tsvector('english', %s), 'sha1', false), "
            "       ('reddit', 'c1', 'alice-smith', '', %s, to_tsvector('english', %s), 'sha2', false) "
            "RETURNING id", (ALICE, ALICE, MIDTERM, MIDTERM))
        ids = [r[0] for r in cur.fetchall()]
        for axis, evidence_id in enumerate(ids):
            vec = [0.0] * 384
            vec[axis] = 1.0
            cur.execute("INSERT INTO evidence_embeddings (evidence_id, embedding, model_version) "
                        "VALUES (%s, %s::vector, 'test')", (evidence_id, str(vec)))
    conn.commit()
    return ids


def test_vector_candidates_rank_by_cosine(pg):
    ids = seed_evidence(pg)
    where, params = chat_retrieve._entity_filter("alice-smith", None)
    qv = [0.0] * 384
    qv[0] = 1.0
    qv[1] = 1e-05          # str() renders this as '1e-05'; pgvector must accept it
    got = chat_retrieve._vector_candidates(where, params, qv, query_fn(pg))
    assert [i for i, _ in got] == ids
    assert got[0][1] > 0.99 and got[1][1] < 0.01


def test_lexical_candidates_use_english_full_text_search(pg):
    ids = seed_evidence(pg)
    where, params = chat_retrieve._entity_filter("alice-smith", None)
    got = chat_retrieve._lexical_candidates(where, params, "office hours", query_fn(pg))
    assert [i for i, _ in got] == [ids[0]]


def test_keyword_search_over_reddit_text(pg):
    truncate(pg, "reddit_text", "reddit_mentions", "reddit_sentiment")
    with pg.cursor() as cur:
        cur.execute("INSERT INTO reddit_text (source_id, source_type, subreddit, body, body_tsv, flagged) "
                    "VALUES ('c1', 'comment', 'NEU', %s, to_tsvector('english', %s), false)", (MIDTERM, MIDTERM))
        cur.execute("INSERT INTO reddit_mentions (mention_id, source_type, source_id, professor_slug, name_key, method) "
                    "VALUES ('m1', 'comment', 'c1', 'alice-smith', 'alice smith', 'exact')")
        cur.execute("INSERT INTO reddit_sentiment (source_type, source_id, professor_slug, sentiment, score) "
                    "VALUES ('comment', 'c1', 'alice-smith', 'positive', 0.8)")
    pg.commit()
    result = chat_search.keyword_search("midterm curve", query_fn(pg), lambda q, limit=5: [])
    assert [c["source_id"] for c in result["comments"]] == ["c1"]
    assert result["comments"][0]["professor_slugs"] == ["alice-smith"]
    assert result["comments"][0]["sentiments"]["alice-smith"]["sentiment"] == "positive"


def test_session_cap_lets_a_few_high_demand_replies_go_free(pg):
    """The per-account cap query runs on PostgreSQL: answers count, our own failures don't,
    and rate_limited replies count only past FREE_RATE_LIMITED_PER_DAY."""
    from rag import chat_throttle
    truncate(pg, "ask_log")
    free = chat_throttle.FREE_RATE_LIMITED_PER_DAY

    def insert(status, n):
        with pg.cursor() as cur:
            for _ in range(n):
                cur.execute("INSERT INTO ask_log (query, mode, result_status, session_token) "
                            "VALUES ('q', 'question', %s, 'acct')", (status,))
        pg.commit()

    def one(sql, params=None):
        found = query_fn(pg)(sql, params)
        return found[0] if found else None

    # Quiet day: the full SESSION_DAILY_CAP applies.
    insert("ok", chat_throttle.SESSION_DAILY_CAP - 1)
    insert("gate_error", 3)
    insert("rate_limited", free)
    assert chat_throttle.session_allowed("acct", one, num_keys=50) == (True, None)
    insert("rate_limited", 1)
    assert chat_throttle.session_allowed("acct", one, num_keys=50) == (False, "rate_limited")


def test_session_cap_lets_a_few_disambiguations_and_catalog_failures_go_free(pg):
    """A "which one do you mean?" reply counts only past FREE_AMBIGUOUS_PER_DAY, and a
    question the name catalog couldn't serve (names_error) never counts."""
    from rag import chat_throttle
    truncate(pg, "ask_log")
    with pg.cursor() as cur:
        for status, n in (("ok", chat_throttle.SESSION_DAILY_CAP - 1), ("names_error", 4),
                          ("ambiguous", chat_throttle.FREE_AMBIGUOUS_PER_DAY)):
            for _ in range(n):
                cur.execute("INSERT INTO ask_log (query, mode, result_status, session_token) "
                            "VALUES ('q', 'question', %s, 'acct')", (status,))
    pg.commit()

    def one(sql, params=None):
        found = query_fn(pg)(sql, params)
        return found[0] if found else None

    assert chat_throttle.session_allowed("acct", one, num_keys=50) == (True, None)
    with pg.cursor() as cur:
        cur.execute("INSERT INTO ask_log (query, mode, result_status, session_token) "
                    "VALUES ('q', 'question', 'ambiguous', 'acct')")
    pg.commit()
    assert chat_throttle.session_allowed("acct", one, num_keys=50) == (False, "rate_limited")


def _moderated_sources(cur, rmp_action, reddit_action, checked=True):
    """Moderation verdicts on one rmp review and one Reddit comment behind seed_evidence's
    two rows, using the columns db/postgres declares. Inside the caller's transaction, which
    it rolls back."""
    at = "now()" if checked else "NULL"
    cur.execute("TRUNCATE rmp_reviews, reddit_text CASCADE")
    cur.execute(f"INSERT INTO rmp_reviews (id, professor_name, comment, mod_action, mod_checked_at) "
                f"VALUES (1, 'Alice Smith', %s, %s, {at})", (ALICE, rmp_action))
    cur.execute(f"INSERT INTO reddit_text (source_id, source_type, subreddit, body, body_tsv, flagged, "
                f"mod_action, mod_checked_at) VALUES ('c1', 'comment', 'NEU', %s, "
                f"to_tsvector('english', %s), false, %s, {at})", (MIDTERM, MIDTERM, reddit_action))


def _both_candidates(conn, monkeypatch, enforce):
    """fetch_evidence over seed_evidence's rows, with a query vector that finds both."""
    import moderation
    monkeypatch.setenv("MODERATION_ENFORCE", "true" if enforce else "false")
    qv = [0.0] * 384
    qv[0] = qv[1] = 1.0
    got = chat_retrieve.fetch_evidence("alice-smith", None, "anything", lambda q: qv,
                                       query_fn(conn), mod=moderation.sql_filter)
    return sorted(c["source"] for c in got)


def test_ask_evidence_leaves_out_what_moderation_hides(pg, monkeypatch):
    seed_evidence(pg)
    cur = pg.cursor()
    try:
        _moderated_sources(cur, rmp_action="block", reddit_action="allow")
        assert _both_candidates(pg, monkeypatch, enforce=True) == ["reddit"]
        assert _both_candidates(pg, monkeypatch, enforce=False) == ["reddit", "rmp"]
        cur.execute("UPDATE rmp_reviews SET mod_action = 'allow'")
        cur.execute("UPDATE reddit_text SET mod_action = 'block'")
        assert _both_candidates(pg, monkeypatch, enforce=True) == ["rmp"]
    finally:
        pg.rollback()


def test_ask_evidence_leaves_out_unchecked_and_missing_sources(pg, monkeypatch):
    seed_evidence(pg)
    cur = pg.cursor()
    try:
        # Unscored rows don't publish on the pages, so Ask doesn't quote them either.
        _moderated_sources(cur, rmp_action=None, reddit_action=None, checked=False)
        assert _both_candidates(pg, monkeypatch, enforce=True) == []
        # An evidence row whose source row is gone can't be checked: it is left out.
        cur.execute("UPDATE rmp_reviews SET mod_checked_at = now()")
        cur.execute("DELETE FROM reddit_text")
        assert _both_candidates(pg, monkeypatch, enforce=True) == ["rmp"]
    finally:
        pg.rollback()


def test_course_facts_carry_each_instructors_slug_and_last_review(pg):
    """Ask's course_teachers tool links each professor and dates their latest review."""
    truncate(pg, "course_catalog", "source_summary", "professors_catalog", "rmp_reviews")
    with pg.cursor() as cur:
        cur.execute("INSERT INTO course_catalog (code, name, department, avg_rating, difficulty) "
                    "VALUES ('CS3500', 'Object-Oriented Design', 'Khoury', 3.9, 4.1)")
        cur.execute("INSERT INTO professors_catalog (slug, name, name_key) VALUES "
                    "('amit-shesh', 'Amit Shesh', 'amit shesh'), ('ben-lerner', 'Ben Lerner', 'ben lerner')")
        cur.execute("INSERT INTO source_summary (professor_slug, course_code, source, rating, difficulty) VALUES "
                    "('amit-shesh', 'CS3500', 'blend', 4.4, 3.9), ('ben-lerner', 'CS3500', 'blend', 3.1, 4.6)")
        cur.execute("INSERT INTO rmp_reviews (professor_name, name_key, course_code, date) VALUES "
                    "('Amit Shesh', 'amit shesh', 'CS3500', '2025-12-10 00:00:00')")
    pg.commit()
    q = query_fn(pg)
    facts = chat_retrieve.fetch_course_facts("CS3500", lambda sql, params=None: (q(sql, params) or [None])[0], q)
    by_slug = {b["slug"]: b for b in facts["instructor_breakdown"]}
    assert set(by_slug) == {"amit-shesh", "ben-lerner"}
    assert by_slug["amit-shesh"]["last_reviewed"] == "2025-12-10"
    assert by_slug["ben-lerner"]["last_reviewed"] == ""


def test_log_ask_stores_the_recorded_calls_as_jsonb(pg):
    """A real insert: the recorded calls go into the jsonb column, NUL characters included
    in what was sent (jsonb rejects \\u0000, which would lose the whole row)."""
    import types
    from rag.chat_question import log_ask
    from rag.key_pool import KeyPool
    from rag.llm_adapter import GroqAdapter, record_calls

    def factory(key):
        def create(**kw):
            msg = types.SimpleNamespace(content="Fair grader ✓ [1].", reasoning=None)
            usage = types.SimpleNamespace(prompt_tokens=1, completion_tokens=2, total_tokens=3)
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg, finish_reason="stop")],
                                         usage=usage)
        return types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))

    adapter = GroqAdapter(KeyPool([{"key": "k", "rpd_limit": 9, "tpd_limit": 9999}]), client_factory=factory)
    with record_calls() as calls:
        adapter.synthesize("system", "is gu\x00ha hard?")
    truncate(pg, "ask_log")

    def write(sql, params):
        with pg.cursor() as cur:
            cur.execute(sql, params)
        pg.commit()

    log_ask(write, "is guha hard?", "question", None, "ok", 1, "Fair grader ✓ [1].", 3, 5, "acct",
            False, llm_calls=calls)
    got = query_fn(pg)("SELECT llm_calls FROM ask_log")[0]["llm_calls"]
    assert got[0]["request"]["messages"][1]["content"] == "is guha hard?"
    assert got[0]["response"]["content"] == "Fair grader ✓ [1]."
