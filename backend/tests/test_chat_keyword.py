import os
import pytest

@pytest.fixture
def chat_client(monkeypatch):
    os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")
    os.environ.setdefault("JWT_SECRET", "test-secret")
    import server
    # Stop the real pool from ever opening a connection during this test.
    monkeypatch.setattr(server, "_get_pool", lambda: (_ for _ in ()).throw(AssertionError("no DB in test")), raising=False)
    monkeypatch.setattr(server, "keyword_search",
        lambda q, qf, pf, limit=20, mod_filter="": {
            "comments": [{"source_id": "c1", "professor_slugs": ["ada-lovelace"],
                "snippet": "great grader", "sentiments": {"ada-lovelace": {"sentiment": "positive", "score": 0.6}},
                "subreddit": "NEU", "permalink": "/r/x", "rank": 0.9}],
            "professors": [{"slug": "ada-lovelace", "name": "Ada Lovelace"}],
        })
    return server.app.test_client()

def test_chat_keyword_returns_results(chat_client):
    resp = chat_client.get("/api/chat?q=grader&mode=keyword",
                           headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["mode"] == "keyword"
    assert isinstance(data["results"][0]["professor_slugs"], list)
    assert "ada-lovelace" in data["results"][0]["professor_slugs"]
    assert "professors" in data
    assert data["professors"][0]["slug"] == "ada-lovelace"

def test_chat_question_mode_requires_account(chat_client):
    # question mode is account-gated: an unauthenticated request is rejected (401)
    # before the orchestrator is ever reached.
    resp = chat_client.post("/api/chat", json={"q": "is Guha hard"},
                           headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 401

def test_chat_short_query(chat_client):
    resp = chat_client.get("/api/chat?q=x", headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 200
    assert resp.get_json() == {"mode": "keyword", "results": []}

def test_chat_bad_limit_defaults(chat_client):
    resp = chat_client.get("/api/chat?q=grader&mode=keyword&limit=abc",
                           headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 200
    assert resp.get_json()["mode"] == "keyword"

def test_chat_limit_and_query_are_clamped(chat_client, monkeypatch):
    # limit=-1 used to reach Postgres as LIMIT -1 (a DataError, so a 500), and q had
    # no cap short of the 8 KB URL limit.
    import server
    seen = {}

    def fake_search(q, qf, pf, limit=20, mod_filter=""):
        seen.update(q=q, limit=limit)
        return {"comments": [], "professors": []}

    monkeypatch.setattr(server, "keyword_search", fake_search)
    for raw, expected in (("-1", 1), ("0", 1), ("999", 50), ("7", 7)):
        resp = chat_client.get(f"/api/chat?q=grader&mode=keyword&limit={raw}",
                               headers={"Origin": "http://localhost:5173"})
        assert resp.status_code == 200
        assert seen["limit"] == expected
    chat_client.get("/api/chat?q=" + "a" * 5000, headers={"Origin": "http://localhost:5173"})
    assert len(seen["q"]) == server.CHAT_KEYWORD_MAX_CHARS
    # over the cap, the cut falls at a word break, never inside a word
    chat_client.get("/api/chat?q=" + "+".join(["grader"] * 60), headers={"Origin": "http://localhost:5173"})
    assert seen["q"] == " ".join(["grader"] * 28)
    # a last word that ends exactly at the cap is whole, so it stays
    fits = "a" * 192 + " grading"
    assert len(fits) == server.CHAT_KEYWORD_MAX_CHARS
    chat_client.get(f"/api/chat?q={fits} more", headers={"Origin": "http://localhost:5173"})
    assert seen["q"] == fits
    # one letter longer and it doesn't fit, so it goes
    chat_client.get(f"/api/chat?q=a{fits} more", headers={"Origin": "http://localhost:5173"})
    assert seen["q"] == "a" * 193
