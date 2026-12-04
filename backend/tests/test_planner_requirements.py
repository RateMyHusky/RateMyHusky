"""/api/planner/requirements and /api/planner/prerequisites: what the planner checks a plan against."""

import os

os.environ.setdefault("ORACLE_DATABASE_URL", "postgresql://stub")
import planner_requirements  # noqa: E402
import server  # noqa: E402

PROGRAM = {"college": "Khoury", "edition": "current", "url": "https://example.test/cs", "totalHours": 133,
           "sections": [], "concentrations": []}


def test_requirements_by_program_name(monkeypatch):
    monkeypatch.setattr(planner_requirements, "_programs", {"Computer Science, BSCS": PROGRAM})
    client = server.app.test_client()
    resp = client.get("/api/planner/requirements?program=Computer Science, BSCS")
    assert resp.status_code == 200 and resp.get_json()["totalHours"] == 133
    assert client.get("/api/planner/requirements?program=Nope, BS").status_code == 404
    assert client.get("/api/planner/requirements").status_code == 404


def test_missing_file_means_no_programs(monkeypatch, tmp_path):
    monkeypatch.setattr(planner_requirements, "_programs", None)
    monkeypatch.setattr(planner_requirements, "_PATH", tmp_path / "absent.json")
    assert planner_requirements.programs() == {}


def test_prerequisites_are_batched_normalized_and_skip_empty(monkeypatch):
    seen = {}

    def fake_query(sql, params=None):
        seen["codes"] = params[0]
        return [{"code": "CS3500", "prerequisites": "CS 2510"}, {"code": "CS1800", "prerequisites": None}]

    monkeypatch.setattr(server, "query", fake_query)
    resp = server.app.test_client().get("/api/planner/prerequisites?codes=cs 3500,CS3500,CS1800,")
    assert seen["codes"] == ["CS3500", "CS1800"]
    assert resp.get_json() == {"prerequisites": {"CS3500": "CS 2510"}}


def test_no_codes_asks_nothing(monkeypatch):
    monkeypatch.setattr(server, "query", lambda *a, **k: (_ for _ in ()).throw(AssertionError("queried")))
    assert server.app.test_client().get("/api/planner/prerequisites?codes=").get_json() == {"prerequisites": {}}
