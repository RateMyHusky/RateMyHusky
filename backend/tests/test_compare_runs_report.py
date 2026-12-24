import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "rag", "eval"))
import compare_runs  # noqa: E402


def _rec(qid, status="ok", expected=("ok",), cited=(1, 2), answer="Fair [1][2]."):
    return {"question_id": qid, "question": f"q {qid}", "status": status, "answer": answer,
            "cited": list(cited), "sources": [], "answer_hash": f"h_{qid}",
            "expected_status": list(expected)}


def _grade(qid, f, r, cits):
    return {"question_id": qid, "faithfulness": f, "relevance": r, "citations": cits}


def _write(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


def _run(tmp_path, name, records, judge=None, corpus=None, model="m1", sha="s1", cache=None):
    d = tmp_path / name
    d.mkdir()
    _write(d / "answers.json", {
        "complete": True, "stopped": False,
        "cache": cache or {"hits": {"llama": 3}, "paid": {"llama": 7}},
        "corpus": corpus or {"reviews": {"n": 10, "newest": "2026-01-01"}},
        "answers": records})
    if judge is not None:
        _write(d / "judge_grades.json", {"model": model, "prompt_sha": sha, "grades": judge})
    return str(d)


def _fixture(tmp_path, monkeypatch, with_judge=True, name="run"):
    qids = [f"q{i}" for i in range(8)]
    recs = [_rec(q) for q in qids]
    recs.append(_rec("r1", status="out_of_scope", expected=("out_of_scope",), cited=(), answer=""))
    recs.append(_rec("r2", status="ok", expected=("out_of_scope",), cited=(), answer="oops"))
    judge = {f"h_{q}": _grade(q, i % 3, (i + 1) % 3, {"1": True, "2": i % 2 == 0})
             for i, q in enumerate(qids)}
    human = {f"h_{q}": {**_grade(q, (i + 1) % 3 if i == 0 else i % 3, (i + 1) % 3,
                                 {"1": True, "2": i % 2 == 0}), "note": ""}
             for i, q in enumerate(qids[:6])}
    _write(tmp_path / "human.json", {"grades": human})
    _write(tmp_path / "sample.json", {"seed": "s", "rate": 1, "ids": qids[:6]})
    monkeypatch.setattr(compare_runs, "HUMAN_GRADES_PATH", str(tmp_path / "human.json"))
    monkeypatch.setattr(compare_runs, "SAMPLE_PATH", str(tmp_path / "sample.json"))
    return _run(tmp_path, name, recs, judge if with_judge else None)


def test_report_has_ci_kappa_and_ppi_lines(tmp_path, monkeypatch):
    out = compare_runs.report(_fixture(tmp_path, monkeypatch))
    assert "·" not in out
    for metric in ("faithfulness", "relevance", "fully_grounded", "citation_precision"):
        assert any(l.startswith(f"{metric} judge mean") and "95% CI" in l and "n=8" in l
                   for l in out.splitlines()), metric
        assert any(l.startswith(f"{metric} PPI") for l in out.splitlines()), metric
    assert "faithfulness human-only mean" in out and "n=6" in out
    assert "faithfulness agreement exact" in out and "kappa" in out
    assert "citation verdict agreement" in out
    assert "judge model m1 prompt_sha s1" in out
    assert "refusal correctness 0.500" in out and "n=2" in out
    assert "answered rate 1.000" in out
    assert "cache hits llama=3" in out and "paid llama=7" in out
    assert "corpus reviews n=10 newest=2026-01-01" in out


def test_report_without_judge_says_na(tmp_path, monkeypatch):
    out = compare_runs.report(_fixture(tmp_path, monkeypatch, with_judge=False))
    assert "n/a (no judge grades)" in out
    assert "refusal correctness 0.500" in out


def test_report_without_hand_grades_says_na(tmp_path, monkeypatch):
    run = _fixture(tmp_path, monkeypatch)
    _write(tmp_path / "human.json", {"grades": {}})
    out = compare_runs.report(run)
    assert "faithfulness judge mean" in out
    assert "n/a (no hand grades)" in out


def test_per_question_scores():
    recs = [_rec("a"), _rec("b", cited=()), _rec("c", status="out_of_scope", expected=("out_of_scope",))]
    grades = {"h_a": _grade("a", 2, 1, {"1": True, "2": False}),
              "h_b": _grade("b", 1, 2, {}),
              "h_c": _grade("c", 2, 2, {})}
    pq = compare_runs.per_question(recs, grades)
    assert set(pq) == {"a", "b"}
    assert pq["a"] == {"faithfulness": 2, "relevance": 1, "fully_grounded": True,
                       "citation_precision": 0.5}
    assert pq["b"]["fully_grounded"] is False and pq["b"]["citation_precision"] is None


def _pair(tmp_path, monkeypatch, corpus_b=None, model_b="m1", sha_b="s1"):
    ids = ["q1", "q2", "q3"]
    recs_a = [_rec(q) for q in ids]
    recs_b = [_rec(q) for q in ids[:2]] + [_rec("q9")]
    ja = {f"h_{q}": _grade(q, 1, 1, {"1": True, "2": True}) for q in ids}
    jb = {f"h_{q}": _grade(q, 2, 1, {"1": True, "2": True}) for q in ["q1", "q2", "q9"]}
    monkeypatch.setattr(compare_runs, "HUMAN_GRADES_PATH", str(tmp_path / "none.json"))
    monkeypatch.setattr(compare_runs, "SAMPLE_PATH", str(tmp_path / "none2.json"))
    a = _run(tmp_path, "a", recs_a, ja)
    b = _run(tmp_path, "b", recs_b, jb, corpus=corpus_b, model=model_b, sha=sha_b)
    return a, b


def test_compare_warns_on_corpus_change(tmp_path, monkeypatch):
    a, b = _pair(tmp_path, monkeypatch, corpus_b={"reviews": {"n": 11, "newest": "2026-02-01"}})
    assert any(l.startswith("WARNING") and "corpus" in l for l in compare_runs.compare(a, b).splitlines())


def test_compare_warns_on_judge_version_change(tmp_path, monkeypatch):
    a, b = _pair(tmp_path, monkeypatch, model_b="m2", sha_b="s2")
    out = compare_runs.compare(a, b)
    assert any(l.startswith("WARNING") and "judge" in l for l in out.splitlines())
    assert not any(l.startswith("WARNING") and "corpus" in l for l in out.splitlines())


def test_compare_paired_uses_shared_ids_only(tmp_path, monkeypatch):
    a, b = _pair(tmp_path, monkeypatch)
    out = compare_runs.compare(a, b)
    assert not any(l.startswith("WARNING") for l in out.splitlines())
    line = next(l for l in out.splitlines() if l.startswith("faithfulness paired diff"))
    assert " +1.000 " in line and "(B - A)" in line and "n=2" in line
    mc = next(l for l in out.splitlines() if l.startswith("fully_grounded McNemar"))
    assert "a_only=0" in mc and "b_only=2" in mc


def test_compare_prints_judge_agreement_per_run(tmp_path, monkeypatch):
    qids = ["q1", "q2", "q3"]
    recs = [_rec(q) for q in qids]
    ja = {f"h_{q}": _grade(q, 1, 1, {"1": True, "2": True}) for q in qids}
    jb = {f"h_{q}": _grade(q, 2, 1, {"1": True, "2": True}) for q in qids}
    human = {f"h_{q}": {**_grade(q, i % 3, 1, {"1": True, "2": True}), "note": ""}
             for i, q in enumerate(qids)}
    _write(tmp_path / "human.json", {"grades": human})
    _write(tmp_path / "sample.json", {"seed": "s", "rate": 1, "ids": qids})
    monkeypatch.setattr(compare_runs, "HUMAN_GRADES_PATH", str(tmp_path / "human.json"))
    monkeypatch.setattr(compare_runs, "SAMPLE_PATH", str(tmp_path / "sample.json"))
    a = _run(tmp_path, "a", recs, ja)
    b = _run(tmp_path, "b", recs, jb)
    out = compare_runs.compare(a, b)
    assert out.count("faithfulness agreement exact") == 2
    assert out.count("judge model m1 prompt_sha s1") == 2


def test_report_human_only_mean_without_judge_file(tmp_path, monkeypatch):
    out = compare_runs.report(_fixture(tmp_path, monkeypatch, with_judge=False))
    line = next(l for l in out.splitlines() if l.startswith("faithfulness human-only mean"))
    assert "n=6" in line


def test_report_kappa_undefined_without_variance(tmp_path, monkeypatch):
    qids = ["q1", "q2", "q3"]
    recs = [_rec(q) for q in qids]
    g = {f"h_{q}": _grade(q, 2, 2, {"1": True, "2": True}) for q in qids}
    _write(tmp_path / "human.json", {"grades": {h: {**v, "note": ""} for h, v in g.items()}})
    _write(tmp_path / "sample.json", {"seed": "s", "rate": 1, "ids": qids})
    monkeypatch.setattr(compare_runs, "HUMAN_GRADES_PATH", str(tmp_path / "human.json"))
    monkeypatch.setattr(compare_runs, "SAMPLE_PATH", str(tmp_path / "sample.json"))
    out = compare_runs.report(_run(tmp_path, "a", recs, g))
    assert "faithfulness agreement kappa undefined (no variance) n=3" in out
