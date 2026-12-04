"""/api/planner/courses: catalog search for the planner."""

import os

os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")
import server  # noqa: E402

ROW = {"code": "CS3500", "subject": "CS", "number": "3500", "name": "Object-Oriented Design",
       "department": "Computer Science", "credit_min": 4.0, "credit_max": 4.0, "credit_hours": "4",
       "description": "Design.", "prerequisites": "CS 2510 with a minimum grade of D-"}


def test_empty_query_returns_nothing_without_touching_the_db(monkeypatch):
    monkeypatch.setattr(server, "query", lambda *a, **k: (_ for _ in ()).throw(AssertionError("queried")))
    resp = server.app.test_client().get("/api/planner/courses?q=")
    assert resp.get_json() == {"courses": []}


def test_course_shape_and_spaced_code(monkeypatch):
    seen = {}

    def fake_query(sql, params=None):
        seen["params"] = params
        return [dict(ROW)]

    monkeypatch.setattr(server, "query", fake_query)
    monkeypatch.setattr(server, "cache_get", lambda k: None)
    monkeypatch.setattr(server, "cache_set", lambda k, v: None)
    resp = server.app.test_client().get("/api/planner/courses?q=CS 3500&limit=5")
    assert resp.get_json()["courses"] == [{
        "code": "CS 3500", "title": "Object-Oriented Design", "department": "Computer Science",
        "credits": 4.0, "description": "Design.", "prerequisites": "CS 2510 with a minimum grade of D-"}]
    # Code prefix is matched without the space; the limit is the last parameter.
    assert seen["params"][0] == "cs3500%" and seen["params"][-1] == 5
