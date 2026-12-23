import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "rag", "eval"))
import judge_export  # noqa: E402
import judge_import  # noqa: E402


def _rec(qid, status="ok", answer="Fair [1].", expected=("ok",), cited=(1,), nsrc=2):
    sources = [{"n": i + 1, "body": f"body {qid} {i + 1}"} for i in range(nsrc)]
    return {"question_id": qid, "question": f"q {qid}", "status": status, "answer": answer,
            "cited": list(cited), "sources": sources, "answer_hash": f"h_{qid}",
            "expected_status": list(expected)}


def _run(tmp_path, records, complete=True):
    run = tmp_path / "run"
    run.mkdir()
    (run / "answers.json").write_text(json.dumps({"complete": complete, "answers": records}))
    return str(run)


def _records():
    return [_rec("a1", answer="Fair [1] and ok [2].", cited=(1,)),
            _rec("a2"),
            _rec("r1", status="thin_data", answer="", expected=("thin_data",), cited=()),
            _rec("u1", status="ok", answer="  ", cited=()),
            _rec("x1", expected=("thin_data",)),
            _rec("t1", status="ok_teachers", answer="Reviewed for MATH2341: A", cited=())]


def _grade(p, **kw):
    g = {"question_id": p["question_id"], "answer_hash": p["answer_hash"],
         "faithfulness": 2, "relevance": 1, "citations": {str(n): True for n in p["cited"]}}
    g.update(kw)
    return g


def _export_and_write(run, grades_fn=_grade):
    paths = judge_export.export_packets(run, batch_size=1)
    out = os.path.join(run, "judge_out")
    os.makedirs(out)
    for path in paths:
        packets = json.load(open(path))
        json.dump([grades_fn(p) for p in packets], open(os.path.join(out, os.path.basename(path)), "w"))
    return paths


def test_export_skips_refusals_unanswered_and_course_teachers(tmp_path):
    run = _run(tmp_path, _records())
    paths = judge_export.export_packets(run, batch_size=1)
    assert [os.path.basename(p) for p in paths] == ["batch_01.json", "batch_02.json"]
    packets = [p for path in paths for p in json.load(open(path))]
    assert [p["question_id"] for p in packets] == ["a1", "a2"]
    a1 = packets[0]
    assert set(a1) == {"question_id", "answer_hash", "question", "facts", "answer", "cited",
                       "sources"}
    assert a1["facts"] == ""  # a record from before facts were captured
    assert a1["cited"] == [1, 2]  # payload cited union in-text markers
    assert [s["n"] for s in a1["sources"]] == [1, 2]


def test_export_carries_facts(tmp_path):
    rec = {**_rec("a1"), "facts": "<professor_facts>\nOverall rating: 4.2 / 5\n</professor_facts>"}
    [path] = judge_export.export_packets(_run(tmp_path, [rec]))
    assert json.load(open(path))[0]["facts"] == rec["facts"]


def test_export_refuses_incomplete_run(tmp_path):
    run = _run(tmp_path, _records(), complete=False)
    with pytest.raises(SystemExit):
        judge_export.export_packets(run)


def test_import_round_trip(tmp_path):
    run = _run(tmp_path, _records())
    _export_and_write(run)
    result = judge_import.import_grades(run, "claude-opus-5-5")
    saved = json.load(open(os.path.join(run, "judge_grades.json")))
    assert saved == result
    assert saved["model"] == "claude-opus-5-5"
    assert saved["prompt_sha"] == judge_export.prompt_sha()
    assert set(saved["grades"]) == {"h_a1", "h_a2"}
    assert saved["grades"]["h_a1"]["citations"] == {"1": True, "2": True}


def test_import_rejects_missing_grade(tmp_path):
    run = _run(tmp_path, _records())
    paths = judge_export.export_packets(run, batch_size=1)
    os.makedirs(os.path.join(run, "judge_out"))
    p = json.load(open(paths[0]))
    json.dump([_grade(x) for x in p], open(os.path.join(run, "judge_out", "batch_01.json"), "w"))
    with pytest.raises(SystemExit, match="a2"):
        judge_import.import_grades(run, "m")


def test_import_rejects_duplicate_grade(tmp_path):
    run = _run(tmp_path, _records())
    _export_and_write(run)
    p = json.load(open(os.path.join(run, "judge_packets", "batch_01.json")))
    json.dump([_grade(x) for x in p] * 2, open(os.path.join(run, "judge_out", "batch_01.json"), "w"))
    with pytest.raises(SystemExit, match="a1"):
        judge_import.import_grades(run, "m")


def test_import_rejects_unknown_hash(tmp_path):
    run = _run(tmp_path, _records())
    _export_and_write(run, lambda p: _grade(p, answer_hash="nope"))
    with pytest.raises(SystemExit, match="a1"):
        judge_import.import_grades(run, "m")


def test_import_rejects_score_out_of_range(tmp_path):
    run = _run(tmp_path, _records())
    _export_and_write(run, lambda p: _grade(p, faithfulness=3))
    with pytest.raises(SystemExit, match="a1"):
        judge_import.import_grades(run, "m")


def test_import_rejects_bad_citation_key(tmp_path):
    run = _run(tmp_path, _records())
    _export_and_write(run, lambda p: _grade(p, citations={"7": True}))
    with pytest.raises(SystemExit, match="a1"):
        judge_import.import_grades(run, "m")


def test_import_rejects_missing_citation_verdict(tmp_path):
    run = _run(tmp_path, _records())
    _export_and_write(run, lambda p: _grade(p, citations={"1": True}) if p["question_id"] == "a1" else _grade(p))
    with pytest.raises(SystemExit, match="a1"):
        judge_import.import_grades(run, "m")


def test_filled_prompt_contains_rubric_and_json_braces():
    text = judge_export.filled_prompt()
    assert "{rubric}" not in text
    assert "Faithfulness" in text
    assert '"citations"' in text


def test_judge_prompt_confines_judge_to_its_batch_file():
    text = judge_export.filled_prompt()
    assert "Read only the batch file you were given" in text
    assert "MODEL:" not in text  # controller-only header stays out of the judge's view
