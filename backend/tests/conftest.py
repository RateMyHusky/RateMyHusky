import os
import sys

import pytest

# Test modules pin the JWT secret with os.environ.setdefault("JWT_SECRET",
# "test-secret"), which silently loses whenever a real value is already in the
# environment — and importing server or precompute calls load_dotenv(), which
# injects the developer's real .env. Whether the suite passed then came down to
# alphabetical collection order: if a module calling load_dotenv() sorted before
# the module doing the setdefault, every token signed with "test-secret" failed
# to validate and the auth-gated tests 401'd. conftest is imported before any
# test module, so pinning it here makes the suite order- and .env-independent.
# load_dotenv() does not override existing vars, so this value survives.
os.environ["JWT_SECRET"] = "test-secret"

# load_rmp reads the DB URL at import and sys.exits when it is missing,
# so importing it for a pure-logic test (REPLACE_ALLOWED, TABLES) takes the whole
# collection down wherever backend/.env is absent — which is every CI run, since
# ci.yml only checks the repo out. Set here rather than in the test modules for
# the same reason JWT_SECRET is: conftest is imported first, and load_dotenv()
# does not override an existing var. A deliberately unusable value — port 1 —
# so nothing in the unit suite can connect, and a real URL here could never let
# a stray test reach prod. The PG integration tests set their own URL.
os.environ["ORACLE_DATABASE_URL"] = "postgresql://test:test@localhost:1/test"

# Set empty so load_dotenv() can't bring in a real key: with one, the rating
# route and moderate_queue.py would call Groq. Tests that want the Groq path set
# it with monkeypatch and pass a FakeGroq. Groq's free quota is shared with
# production, so no test may reach it. The one exception is an explicit
# RUN_GROQ_LIVE=1 run: the key it's given moves to GROQ_LIVE_KEY, which only
# tests/test_review_agent_live.py reads, so the rest of the suite still sees none.
os.environ["GROQ_LIVE_KEY"] = os.getenv("groq1", "") if os.getenv("RUN_GROQ_LIVE") == "1" else ""
os.environ["groq1"] = ""


class FakeGroq:
    """Stands in for the OpenAI-package client moderation_groq.check calls. Each
    entry of `replies` is the reply text, or an exception to raise; the last one
    repeats. `calls` records each request's keyword arguments. Each reply reports
    `tokens` as its usage.total_tokens."""

    def __init__(self, *replies, tokens=500):
        self.replies = list(replies) or ["ALLOW"]
        self.tokens = tokens
        self.calls = []
        self.chat = type("Chat", (), {})()
        self.chat.completions = type("Completions", (), {})()
        self.chat.completions.create = self._create

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        message = type("Message", (), {"content": reply})()
        usage = type("Usage", (), {"total_tokens": self.tokens})()
        return type("Response", (), {"choices": [type("Choice", (), {"message": message})()],
                                     "usage": usage})()


class GroqRateLimited(Exception):
    status_code = 429


FakeGroq.RateLimited = GroqRateLimited


@pytest.fixture
def fake_groq():
    return FakeGroq


@pytest.fixture(autouse=True)
def _no_background_ask_log_purge(monkeypatch):
    """Tests that set RAILWAY_ENVIRONMENT would otherwise start the hourly ask_log
    purge thread, which races the tests that drive the purge clock themselves.
    Marked as just run; a test that wants the purge resets "last" itself."""
    server = sys.modules.get("server")
    if server is not None:
        monkeypatch.setitem(server._ask_log_purge, "last", float("inf"))


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """Every test starts with empty rate limit buckets. They count real seconds, so
    without this a fast or reordered run 429s a test for its neighbors' requests."""
    server = sys.modules.get("server")
    if server is not None:
        server.limiter.reset()


@pytest.fixture
def render_client(monkeypatch):
    """A Flask test client for the render blueprint with the server's data
    view functions stubbed, so no DB is needed."""
    import render

    # Stubs returning Flask-like JSON via a tiny fake response object.
    class FakeResp:
        def __init__(self, data, status=200):
            self._data = data
            self.status_code = status
        def get_json(self):
            return self._data

    def fake_professor_payload(slug):
        if slug == "missing":
            return None
        return {
            "version": 2,
            "identity": {"slug": "francis-georges", "name": "Francis Georges",
                         "department": "Economics", "college": "CSSH",
                         "imageUrl": None, "focusX": 50.0, "focusY": 30.0},
            "summary": {"rating": 4.25, "difficulty": 2.9, "wouldTakeAgainPct": 83,
                        "numRatings": 2686, "numComments": 1, "hoursPerWeek": None,
                        "bySource": {"rmp": {"rating": 4.25, "numRatings": 2686}}},
            "sources": {"rmp": {
                "available": True, "rating": 4.25, "difficulty": 2.9, "wouldTakeAgainPct": 83,
                "numRatings": 2686, "professorUrl": None,
                "ratingDistribution": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 1},
                "gradeDistribution": {},
                "reviews": [{"course": "ECON1115", "quality": 5, "difficulty": 3,
                             "date": "2024", "comment": "Excellent lecturer."}]},
                        "survey": {"available": False, "rating": None, "numRatings": 0,
                                   "hoursPerWeek": None,
                                   "ratingDistribution": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0},
                                   "gradeDistribution": {}}},
            "courses": [{"code": "ECON1115", "name": "Macroeconomics", "rating": 5.0,
                         "difficulty": 3.0, "numRatings": 1,
                         "ratingDistribution": {"1": 0, "2": 0, "3": 0, "4": 0, "5": 1},
                         "terms": ["Fall 2026"], "lastTerm": "Fall 2026", "hasPage": True}],
            "lastTaught": "Fall 2026",
            "redditMentions": [],
        }

    def fake_colleagues(department, exclude_slug):
        return [{"name": "Alice Smith", "slug": "alice-smith", "avgRating": 4.5, "totalRatings": 30}]

    def fake_course_payload(code):
        if code == "missing":
            return None
        return {
            "code": "ECON1115", "name": "Macroeconomics", "department": "Economics",
            "catalog": {"description": "Covers the macroeconomy.", "credits": "4",
                        "prerequisites": "ECON 1116 with a minimum grade of D-", "corequisites": None,
                        "nupath": ["Analyzing/Using Data", "Societies/Institutions"]},
            "summary": {"rating": 4.1, "difficulty": 2.5, "numRatings": 342, "hoursPerWeek": None,
                        "bySource": {"rmp": {"rating": 4.1, "numRatings": 342}}},
            "professors": [{"slug": "francis-georges", "name": "Francis Georges", "imageUrl": None,
                            "focusX": 50.0, "focusY": 30.0, "rating": 4.1, "difficulty": 2.5,
                            "numRatings": 342}],
            "history": {"lastOffered": "Fall 2026"},
        }

    def fake_stats():
        return FakeResp([
            {"label": "Professors", "value": "9.3K"},
            {"label": "Courses", "value": "5K"},
            {"label": "Comments", "value": "120K"},
            {"label": "Departments", "value": "180"},
        ])

    def fake_professors_catalog():
        return FakeResp({"professors": [
            {"name": "Francis Georges", "slug": "francis-georges",
             "department": "Economics", "avgRating": 4.25},
        ], "total": 9329, "page": 1, "totalPages": 466})

    def fake_courses_catalog():
        return FakeResp({"courses": [
            {"code": "ECON1115", "name": "Macroeconomics",
             "department": "Economics", "avgRating": 4.1},
        ], "total": 5013, "page": 1, "totalPages": 251})

    def fake_departments_hub():
        return FakeResp({"departments": [
            {"slug": "computer-science", "name": "Computer Science",
             "professorCount": 214, "avgRating": 3.9},
        ], "total": 80})

    def fake_department_hub_detail(slug):
        if slug == "missing":
            return ({"error": "not found"}, 404)
        return FakeResp({
            "name": "Computer Science", "slug": "computer-science",
            "professorCount": 1, "avgRating": 4.25,
            "professors": [
                {"name": "Francis Georges", "slug": "francis-georges",
                 "avgRating": 4.25, "difficulty": 2.9,
                 "wouldTakeAgainPct": 83, "totalRatings": 2686},
            ],
        })

    monkeypatch.setattr(render, "_get_professor_payload", lambda: fake_professor_payload, raising=False)
    monkeypatch.setattr(render, "_get_colleagues", lambda: fake_colleagues, raising=False)
    monkeypatch.setattr(render, "_get_course_payload", lambda: fake_course_payload, raising=False)
    monkeypatch.setattr(render, "_get_stats_view", lambda: fake_stats, raising=False)
    monkeypatch.setattr(render, "_get_professors_catalog_view", lambda: fake_professors_catalog, raising=False)
    monkeypatch.setattr(render, "_get_courses_catalog_view", lambda: fake_courses_catalog, raising=False)
    monkeypatch.setattr(render, "_get_departments_hub_view", lambda: fake_departments_hub, raising=False)
    monkeypatch.setattr(render, "_get_department_hub_detail_view", lambda: fake_department_hub_detail, raising=False)

    from flask import Flask
    app = Flask(__name__)
    app.register_blueprint(render.render_bp)
    return app.test_client()
