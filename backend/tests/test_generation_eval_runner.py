import json, os, sys, types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "rag", "eval"))


def _write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_load_questions_without_local_file(tmp_path):
    from eval_common import load_questions
    main = _write(tmp_path / "q.json", [{"id": "a"}, {"id": "b"}])
    assert load_questions((main, str(tmp_path / "missing.json"))) == [{"id": "a"}, {"id": "b"}]


def test_load_questions_joins_both_files(tmp_path):
    from eval_common import load_questions
    main = _write(tmp_path / "q.json", [{"id": "a"}])
    local = _write(tmp_path / "r.json", [{"id": "r1"}])
    assert [q["id"] for q in load_questions((main, local))] == ["a", "r1"]


def test_load_questions_duplicate_id_exits(tmp_path):
    from eval_common import load_questions
    main = _write(tmp_path / "q.json", [{"id": "a"}])
    local = _write(tmp_path / "r.json", [{"id": "a"}])
    with pytest.raises(SystemExit) as e:
        load_questions((main, local))
    assert "a" in str(e.value)


def test_expected_status_list():
    from run_generation_eval import deterministic_checks
    rec = {"status": "out_of_scope", "expected_status": ["thin_data", "out_of_scope"]}
    assert deterministic_checks(rec, 0)["status_ok"] is True


def test_expected_statuses_and_expects_answer():
    from eval_common import expected_statuses, expects_answer
    assert expected_statuses({}) == ["ok"]
    assert expected_statuses({"expected_status": "thin_data"}) == ["thin_data"]
    assert expects_answer({"expected_status": ["thin_data", "ok_partial"]}) is True
    assert expects_answer({"expected_status": "thin_data"}) is False


def test_is_answered():
    from eval_common import is_answered
    assert is_answered({"status": "ok", "answer": "x"}) is True
    assert is_answered({"status": "ok", "answer": "  "}) is False
    assert is_answered({"status": "thin_data", "answer": "x"}) is False


def test_answer_hash_changes_with_answer_and_sources():
    from eval_common import answer_hash
    rec = {"question": "q", "answer": "a [1]", "sources": [{"body": "one"}, {"body": "two"}]}
    assert answer_hash(rec) == answer_hash(dict(rec))
    assert len(answer_hash(rec)) == 16
    assert answer_hash({**rec, "answer": "b [1]"}) != answer_hash(rec)
    assert answer_hash({**rec, "sources": [{"body": "one"}, {"body": "2"}]}) != answer_hash(rec)
    assert answer_hash({**rec, "facts": "Overall rating: 4.2 / 5"}) != answer_hash(rec)


def test_facts_text_keeps_facts_and_drops_question_comments_and_instruction():
    from run_generation_eval import facts_text
    user = ("<question>is guha hard?</question>\n\n"
            "<professor_facts>\nName: Olin Guha\nOverall rating: 4.2 / 5\n</professor_facts>\n\n"
            "<student_comments>\n[1] (RMP): fair grader\n</student_comments>\n\n"
            "Answer the question using ONLY the provided evidence.")
    assert facts_text(user) == ("<professor_facts>\nName: Olin Guha\nOverall rating: 4.2 / 5\n"
                                "</professor_facts>")


def test_facts_text_multi_entity_and_course_list():
    from run_generation_eval import facts_text
    multi = ("<question>q</question>\n\n"
             '<entity_facts id="E1" entity="A">\nName: A\n</entity_facts>\n'
             "<student_comments>\n[1] (RMP): x\n</student_comments>\n\n"
             '<entity_facts id="E2" entity="B">\nName: B\n</entity_facts>\n'
             "<student_comments>\n[2] (RMP): y\n</student_comments>\n\n"
             "Answer the question using ONLY the provided evidence. Briefly cover EACH named entity.")
    assert facts_text(multi) == ('<entity_facts id="E1" entity="A">\nName: A\n</entity_facts>\n\n'
                                 '<entity_facts id="E2" entity="B">\nName: B\n</entity_facts>')
    course_list = ("<topic>ml</topic>\n\n<matched_courses>\n- CS4100 AI\n</matched_courses>\n\n"
                   "Write 1-2 sentences naming the most relevant matches.")
    assert facts_text(course_list) == ("<topic>ml</topic>\n\n<matched_courses>\n- CS4100 AI\n"
                                       "</matched_courses>")
    assert facts_text("") == ""


def test_stopped_answer_is_discarded(tmp_path, monkeypatch):
    import eval_common, run_generation_eval
    from rag import key_pool
    from rag.eval.call_cache import CallCache

    runs = tmp_path / "runs"
    runs.mkdir()
    monkeypatch.setattr(eval_common, "RUNS_DIR", str(runs))
    monkeypatch.setattr(run_generation_eval, "connect", lambda: object())
    monkeypatch.setattr(run_generation_eval, "make_query_fns",
                        lambda conn: (lambda *a, **k: [], lambda *a, **k: None))
    monkeypatch.setattr(run_generation_eval, "corpus_fingerprint", lambda q: {})
    monkeypatch.setattr(key_pool, "KeyPool", lambda: types.SimpleNamespace(entries=[{}]))
    monkeypatch.setattr(run_generation_eval.time, "sleep", lambda s: None)

    cache = CallCache(str(tmp_path / "cache"))
    calls = []

    def handle_question(q, session, deps):
        calls.append(q)
        cache.stopped = "Groq keys out for m"
        return {"mode": "error", "message": "x"}, 200
    fake_cq = types.SimpleNamespace(handle_question=handle_question)
    monkeypatch.setattr(run_generation_eval, "neutralize_throttle", lambda: fake_cq)

    questions = [{"id": "q1", "question": "one", "mode": "x"},
                 {"id": "q2", "question": "two", "mode": "x"}]
    assert run_generation_eval.run(questions, "t", None, cache=cache) == 1

    [run_dir] = list(runs.iterdir())
    data = json.loads((run_dir / "answers.json").read_text(encoding="utf-8"))
    assert data["answers"] == []
    assert data["complete"] is False
    assert data["stopped"] == "Groq keys out for m"
    assert calls == ["one"]


def test_mixed_expected_list_landing_on_refusal_needs_no_answer():
    from run_generation_eval import deterministic_checks
    rec = {"status": "thin_data", "expected_status": ["ok", "thin_data"], "answer": ""}
    c = deterministic_checks(rec, 0)
    assert c["status_ok"] and c["answer_nonempty"]
    assert deterministic_checks({**rec, "status": "ok"}, 0)["answer_nonempty"] is False


def test_course_teachers_meets_an_ok_label_and_is_not_gradable():
    from run_generation_eval import deterministic_checks
    from eval_common import is_answered, is_gradable
    rec = {"status": "ok_teachers", "expected_status": ["ok"], "answer": "Reviewed for MATH2341: ..."}
    assert all(deterministic_checks(rec, 0).values())
    assert is_answered(rec) and not is_gradable(rec)
    assert is_gradable({**rec, "status": "ok"})
    assert deterministic_checks({**rec, "expected_status": ["thin_data"]}, 0)["status_ok"] is False


def test_facts_text_drops_note_and_previous_answer():
    from run_generation_eval import facts_text
    user = ("<previous_answer>Guha is fair.</previous_answer>\n<question>exams?</question>\n\n"
            "<note>None of the comments mention a textbook.</note>\n\n"
            "<professor_facts>\nName: Olin Guha\n</professor_facts>")
    assert facts_text(user) == "<professor_facts>\nName: Olin Guha\n</professor_facts>"


def test_course_teachers_answer_comes_from_message(tmp_path, monkeypatch):
    import eval_common, run_generation_eval
    from rag import key_pool
    from rag.eval.call_cache import CallCache

    runs = tmp_path / "runs"
    runs.mkdir()
    monkeypatch.setattr(eval_common, "RUNS_DIR", str(runs))
    monkeypatch.setattr(run_generation_eval, "connect", lambda: object())
    monkeypatch.setattr(run_generation_eval, "make_query_fns",
                        lambda conn: (lambda *a, **k: [], lambda *a, **k: None))
    monkeypatch.setattr(run_generation_eval, "corpus_fingerprint", lambda q: {})
    monkeypatch.setattr(key_pool, "KeyPool", lambda: types.SimpleNamespace(entries=[{}]))
    monkeypatch.setattr(run_generation_eval.time, "sleep", lambda s: None)

    captured = {}

    def build_deps(*a, **k):
        captured["log"] = a[4]
        return object()
    monkeypatch.setattr(run_generation_eval, "build_deps", build_deps)

    def handle_question(q, session, deps):
        captured["log"].append((None, None, None, "ok_teachers", None, None, 0))
        return {"mode": "course_teachers", "message": "Reviewed for MATH2341: A, B"}, 200
    monkeypatch.setattr(run_generation_eval, "neutralize_throttle",
                        lambda: types.SimpleNamespace(handle_question=handle_question))

    q = [{"id": "c03", "question": "compare MATH2341 professors?", "mode": "course"}]
    assert run_generation_eval.run(q, "t", None, cache=CallCache(str(tmp_path / "cache"))) == 0
    [run_dir] = list(runs.iterdir())
    [rec] = json.loads((run_dir / "answers.json").read_text(encoding="utf-8"))["answers"]
    assert rec["answer"] == "Reviewed for MATH2341: A, B"
    assert rec["checks_passed"] is True
