"""Ask stores every model request a question makes (prompt, reply, reasoning, error, tokens,
time) in ask_log.llm_calls: llm_adapter.record_calls collects them, log_ask writes them."""
import json
import types

from rag.chat_question import handle_question, log_ask
from rag.key_pool import KeyPool
from rag.llm_adapter import GroqAdapter, LLMUnavailable, RECORD_MAX_CHARS, record_calls

KEYS = [{"key": "secret-k1", "rpd_limit": 1000, "tpd_limit": 500000},
        {"key": "secret-k2", "rpd_limit": 1000, "tpd_limit": 500000}]
CLASSIFY_JSON = ('{"on_topic": true, "about_site": false, "professors_or_courses": ["Guha"], '
                 '"looks_like_injection": false}')


def _adapter(replies, keys=KEYS):
    """An adapter whose client answers each request with the next entry of replies: a
    string is the reply, an exception is raised."""
    replies = list(replies)

    def factory(key):
        class Completions:
            @staticmethod
            def create(**kw):
                reply = replies.pop(0)
                if isinstance(reply, Exception):
                    raise reply
                msg = types.SimpleNamespace(content=reply, reasoning="thinking about it")
                usage = types.SimpleNamespace(prompt_tokens=30, completion_tokens=12, total_tokens=42)
                choice = types.SimpleNamespace(message=msg, finish_reason="stop")
                return types.SimpleNamespace(choices=[choice], usage=usage)
        return types.SimpleNamespace(chat=types.SimpleNamespace(completions=Completions))

    return GroqAdapter(KeyPool([dict(k) for k in keys]), client_factory=factory)


def _rate_limited():
    e = Exception("429 Rate limit reached on tokens per minute (TPM)")
    e.status_code = 429
    return e


def test_a_call_records_what_was_sent_and_what_came_back():
    adapter = _adapter(["Students say fair [1]."])
    with record_calls() as calls:
        adapter.synthesize("SYSTEM PROMPT", "QUESTION AND COMMENTS", max_tokens=250)
    assert len(calls) == 1
    c = calls[0]
    assert c["purpose"] == "synthesize" and c["model"] == GroqAdapter.SYNTH_MODEL
    assert c["request"]["messages"] == [{"role": "system", "content": "SYSTEM PROMPT"},
                                        {"role": "user", "content": "QUESTION AND COMMENTS"}]
    assert c["request"]["max_tokens"] == 250
    assert c["response"] == {"content": "Students say fair [1].", "reasoning": "thinking about it",
                             "finish_reason": "stop",
                             "usage": {"prompt_tokens": 30, "completion_tokens": 12,
                                       "total_tokens": 42}}
    assert c["error"] is None and c["attempt"] == 0 and c["key_slot"] == 0
    assert isinstance(c["latency_ms"], int)


def test_the_record_never_holds_a_key():
    adapter = _adapter([CLASSIFY_JSON])
    with record_calls() as calls:
        adapter.classify("is guha hard")
    assert "secret-k" not in json.dumps(calls)


def test_a_429_and_its_retry_are_both_recorded():
    adapter = _adapter([_rate_limited(), CLASSIFY_JSON])
    with record_calls() as calls:
        assert adapter.classify("is guha hard")["error"] is False
    assert [(c["attempt"], c["key_slot"]) for c in calls] == [(0, 0), (1, 1)]
    assert calls[0]["error"]["status"] == 429 and calls[0]["response"] is None
    assert calls[1]["response"]["content"] == CLASSIFY_JSON


def test_a_failed_call_records_its_error():
    adapter = _adapter([ValueError("upstream timeout")])
    with record_calls() as calls:
        try:
            adapter.synthesize("S", "U")
        except LLMUnavailable:
            pass
    assert calls[0]["error"]["type"] == "ValueError"
    assert calls[0]["error"]["message"] == "upstream timeout"


def test_no_free_key_is_recorded_though_nothing_was_sent():
    adapter = _adapter([], keys=[])
    with record_calls() as calls:
        assert adapter.classify("is guha hard")["error"] is True
    assert len(calls) == 1 and calls[0]["key_slot"] is None
    assert calls[0]["error"]["type"] == "LLMUnavailable"


def test_conduct_check_is_recorded():
    adapter = _adapter(['{"conduct_claim": false}'])
    with record_calls() as calls:
        adapter.check_conduct("Students say the exams are fair.")
    assert calls[0]["purpose"] == "check_conduct"
    assert "Students say the exams are fair." in calls[0]["request"]["messages"][0]["content"]


def test_nothing_is_recorded_outside_record_calls():
    adapter = _adapter([CLASSIFY_JSON, CLASSIFY_JSON])
    with record_calls() as calls:
        pass
    adapter.classify("is guha hard")
    assert calls == []


def test_nul_characters_are_dropped_and_long_text_is_cut():
    # jsonb rejects \u0000; a failed insert would lose the question's whole row.
    adapter = _adapter(["ok"])
    with record_calls() as calls:
        adapter.synthesize("S", "a\x00b" + "x" * (RECORD_MAX_CHARS + 10))
    user = calls[0]["request"]["messages"][1]["content"]
    assert "\x00" not in user and user.startswith("ab") and len(user) == RECORD_MAX_CHARS


def test_log_ask_writes_the_calls_as_json_before_flagged():
    logged = []
    log_ask(lambda sql, params: logged.append((sql, params)), "q", "question", None, "ok", 0,
            "a", 42, 10, "acct", False, llm_calls=[{"purpose": "classify"}])
    sql, params = logged[0]
    assert "%s::jsonb" in sql and sql.count("%s") == len(params)
    assert json.loads(params[9]) == [{"purpose": "classify"}] and params[-1] is False


def test_log_ask_writes_null_without_calls():
    logged = []
    log_ask(lambda sql, params: logged.append(params), "q", "question", None, "too_long", 0,
            None, 0, 1, "acct", False)
    assert logged[0][9] is None


def test_handle_question_logs_the_recorded_calls():
    logged = []
    calls = [{"purpose": "classify", "response": {"content": "{}"}}]
    deps = types.SimpleNamespace(
        num_keys=1, query_one_fn=lambda sql, params=(): {"c": 0},
        log_fn=lambda sql, params: logged.append(params), llm_calls=calls,
        gate_fn=lambda q: {"ok": False, "status": "off_topic", "message": "no",
                           "professors_or_courses": [], "professor_or_course": None})
    handle_question("pasta recipe", "acct", deps)
    assert logged[-1][3] == "off_topic" and json.loads(logged[-1][9]) == calls


def _chat_route(monkeypatch, adapter):
    """The real /api/chat route and handle_question, with the model replies from adapter, the
    reads stubbed and the ask_log writes captured."""
    import os
    os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")
    os.environ.setdefault("JWT_SECRET", "test-secret")
    import server
    from tests.test_chat_question import _auth_headers
    logged = []
    monkeypatch.setattr(server, "CHAT_ENABLED", True)
    monkeypatch.setattr(server, "_chat_adapter", adapter)
    monkeypatch.setattr(server, "query_one", lambda sql, params=(): {"c": 0})
    monkeypatch.setattr(server, "query", lambda sql, params=(): [])
    monkeypatch.setattr(server, "_chat_write",
                        lambda sql, params=(): logged.append((sql, params)) if "ask_log" in sql else None)
    return server.app.test_client(), _auth_headers(), logged


OFF_TOPIC_JSON = ('{"on_topic": false, "about_site": false, "professors_or_courses": [], '
                  '"looks_like_injection": false}')


def test_the_chat_route_stores_the_calls_it_made(monkeypatch):
    client, headers, logged = _chat_route(monkeypatch, _adapter([OFF_TOPIC_JSON]))
    resp = client.post("/api/chat", json={"q": "pasta recipe"}, headers=headers)
    assert resp.status_code == 200
    inserts = [p for sql, p in logged if sql.lstrip().startswith("INSERT INTO ask_log")]
    assert len(inserts) == 1
    calls = json.loads(inserts[0][9])
    assert [c["purpose"] for c in calls] == ["classify"]
    assert calls[0]["response"]["content"] == OFF_TOPIC_JSON


def test_a_nul_in_the_question_still_stores_its_row(monkeypatch):
    # psycopg2 refuses a NUL in a string, and a lost row is a lost strike.
    client, headers, logged = _chat_route(monkeypatch, _adapter([OFF_TOPIC_JSON]))
    client.post("/api/chat", json={"q": "pasta recipe\x00"}, headers=headers)
    inserts = [p for sql, p in logged if sql.lstrip().startswith("INSERT INTO ask_log")]
    assert len(inserts) == 1 and inserts[0][0] == "pasta recipe"
    assert not any("\x00" in str(v) for v in inserts[0])


def test_a_lone_surrogate_in_the_question_still_stores_its_row(monkeypatch):
    # Flask's JSON parser lets "\ud800" through as an unpaired surrogate: psycopg2 can't encode
    # it for the query column, and json.dumps writes it as \ud800, which jsonb rejects.
    client, headers, logged = _chat_route(monkeypatch, _adapter([OFF_TOPIC_JSON]))
    client.post("/api/chat", data='{"q": "pasta recipe\\ud800"}',
                content_type="application/json", headers=headers)
    inserts = [p for sql, p in logged if sql.lstrip().startswith("INSERT INTO ask_log")]
    assert len(inserts) == 1
    for v in inserts[0]:
        if isinstance(v, str):
            v.encode("utf-8")  # raises on a lone surrogate
            assert "\\ud8" not in v.lower()


def test_a_lone_surrogate_is_replaced_in_recorded_calls():
    adapter = _adapter(["ok"])
    with record_calls() as calls:
        adapter.synthesize("S", "a\ud800b")
    json.dumps(calls, ensure_ascii=False).encode("utf-8")
    assert "\\ud8" not in json.dumps(calls).lower()
