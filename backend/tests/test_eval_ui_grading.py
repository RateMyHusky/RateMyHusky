import json, os, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "rag", "eval"))


def _rec(qid, answer="Prof X is great [1].", status="ok", checks_passed=True):
    return {"question_id": qid, "question": f"question {qid}?", "answer": answer, "status": status,
            "checks_passed": checks_passed, "sources": [{"n": 1, "source": "rmp", "body": "b"}]}


def _write_run(runs_dir, name, records):
    d = runs_dir / name
    d.mkdir(parents=True)
    (d / "answers.json").write_text(json.dumps({"answers": records}), encoding="utf-8")


@pytest.fixture
def env(tmp_path, monkeypatch):
    import eval_ui
    runs = tmp_path / "runs"
    runs.mkdir()
    sample = tmp_path / "human_sample.json"
    sample.write_text(json.dumps({"seed": "s", "rate": 0.5, "ids": ["q3", "q1", "q2"]}))
    monkeypatch.setattr(eval_ui, "RUNS_DIR", str(runs))
    monkeypatch.setattr(eval_ui, "SAMPLE_PATH", str(sample))
    monkeypatch.setattr(eval_ui, "HUMAN_GRADES_PATH", str(tmp_path / "human_grades.local.json"))
    client = eval_ui.create_app().test_client()
    return client, runs, sample


def _grade(client, run, qid, **kw):
    body = {"question_id": qid, "faithfulness": 2, "relevance": 1, "citations": {"1": True}, "note": ""}
    body.update(kw)
    return client.post(f"/api/run/{run}/grade", json=body)


def test_next_follows_sample_order_not_failures_first(env):
    client, runs, _ = env
    _write_run(runs, "A", [_rec("q1"), _rec("q2"), _rec("q3"),
                           _rec("q9", checks_passed=False)])
    d = client.get("/api/run/A/next").get_json()
    assert d["record"]["question_id"] == "q3"
    d = _grade(client, "A", "q3").get_json()
    assert d["record"]["question_id"] == "q1"
    d = _grade(client, "A", "q1").get_json()
    assert d["record"]["question_id"] == "q2"
    d = _grade(client, "A", "q2").get_json()
    assert d["record"] is None  # q9 is outside the sample, never served
    assert d["graded"] == 3 and d["total"] == 3


def test_refused_sample_question_skipped(env):
    client, runs, _ = env
    _write_run(runs, "A", [_rec("q3", answer="", status="out_of_scope"), _rec("q1")])
    assert client.get("/api/run/A/next").get_json()["record"]["question_id"] == "q1"


def test_course_teachers_sample_question_skipped(env):
    client, runs, _ = env
    _write_run(runs, "A", [_rec("q3", answer="Reviewed for MATH2341: A", status="ok_teachers"),
                           _rec("q1")])
    assert client.get("/api/run/A/next").get_json()["record"]["question_id"] == "q1"


def test_grade_carries_over_identical_answer(env):
    client, runs, _ = env
    _write_run(runs, "A", [_rec("q3")])
    _write_run(runs, "B", [_rec("q3"), _rec("q1")])
    _grade(client, "A", "q3")
    d = client.get("/api/run/B/next").get_json()
    assert d["record"]["question_id"] == "q1"
    assert d["graded"] == 1 and d["total"] == 2


def test_changed_answer_needs_regrade(env):
    client, runs, _ = env
    _write_run(runs, "A", [_rec("q3")])
    _write_run(runs, "B", [_rec("q3", answer="A different answer [1].")])
    _grade(client, "A", "q3")
    assert client.get("/api/run/B/next").get_json()["record"]["question_id"] == "q3"


def test_grade_unknown_question_rejected(env):
    client, runs, _ = env
    _write_run(runs, "A", [_rec("q3")])
    r = _grade(client, "A", "nope")
    assert r.status_code == 404


def test_missing_sample_file_serves_nothing(env):
    client, runs, sample = env
    sample.unlink()
    _write_run(runs, "A", [_rec("q1")])
    d = client.get("/api/run/A/next").get_json()
    assert d["record"] is None and "human_sample.py --build" in d["message"]


def test_rubric_route(env):
    from rubric import rubric_text
    client, _, _ = env
    assert client.get("/api/rubric").get_json() == {"text": rubric_text()}


def test_save_shortcut_ignores_enter_on_rubric_summary():
    html = open(os.path.join(os.path.dirname(__file__), "..", "rag", "eval", "eval_ui.html"),
                encoding="utf-8").read()
    assert 'e.target.tagName === "SUMMARY"' in html
