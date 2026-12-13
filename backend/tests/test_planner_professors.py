"""/api/planner/professors: batched professor comparison data for the planner."""

import os

os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")
import server  # noqa: E402
from course_page import build_planner_professors  # noqa: E402


def _prof(slug, name, n, **kw):
    return {"slug": slug, "name": name, "imageUrl": None, "rating": 4.0, "difficulty": 3.0,
            "numRatings": n, "lastTerm": "Fall 2025", "avgClassSize": 80, **kw}


PAYLOAD = {
    "code": "CS3000", "name": "Algorithms", "summary": {"rating": 4.1},
    "professors": [_prof("a-old", "Old Reviewed", 50), _prof("b-new", "New Reviewed", 10)],
    "history": {"recentInstructors": [
        {"slug": "b-new", "name": "New Reviewed", "imageUrl": None, "rating": 4.5, "numRatings": 10,
         "terms": ["Fall 2025"], "wouldTakeAgainPct": 88},
        {"slug": None, "name": "Unmatched Person", "imageUrl": None, "rating": None, "numRatings": None,
         "terms": ["Spring 2026"], "wouldTakeAgainPct": None},
    ]},
}


def test_recent_teachers_come_first_and_unmatched_are_kept():
    out = build_planner_professors(PAYLOAD)
    assert [p["name"] for p in out["professors"]] == ["New Reviewed", "Unmatched Person", "Old Reviewed"]
    new = out["professors"][0]
    assert new["wouldTakeAgainPct"] == 88 and new["taughtRecently"] and new["recentTerms"] == ["Fall 2025"]
    assert out["professors"][1]["numRatings"] == 0 and out["professors"][1]["slug"] is None
    assert out["professors"][2]["taughtRecently"] is False


def test_no_history_still_lists_reviewed_professors():
    out = build_planner_professors({**PAYLOAD, "history": None})
    assert [p["name"] for p in out["professors"]] == ["Old Reviewed", "New Reviewed"]
    assert not any(p["taughtRecently"] for p in out["professors"])


def test_endpoint_normalizes_dedupes_and_skips_unknown(monkeypatch):
    seen = []

    def fake_payload(code):
        seen.append(code)
        return PAYLOAD if code == "CS3000" else None

    monkeypatch.setattr(server, "course_payload", fake_payload)
    resp = server.app.test_client().get("/api/planner/professors?codes=cs 3000,CS3000,NOPE1,")
    assert seen == ["CS3000", "NOPE1"]
    assert list(resp.get_json()["courses"]) == ["CS3000"]
