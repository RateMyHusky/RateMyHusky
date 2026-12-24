import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "rag", "eval"))
import human_sample  # noqa: E402
import rubric  # noqa: E402


def _qs(n, start=0, status="ok"):
    return [{"id": f"q{i:03d}", "question": "x", "expected_status": status}
            for i in range(start, start + n)]


def test_in_sample_deterministic():
    a = [human_sample.in_sample(f"q{i}", "s", 0.4) for i in range(200)]
    b = [human_sample.in_sample(f"q{i}", "s", 0.4) for i in range(200)]
    assert a == b
    assert 0 < sum(a) < 200


def test_rate_roughly_holds():
    hits = sum(human_sample.in_sample(f"id{i}", "seed", 0.4) for i in range(10000))
    assert 0.38 <= hits / 10000 <= 0.42


def test_new_questions_keep_old_members(tmp_path):
    path = str(tmp_path / "sample.json")
    old = human_sample.build_sample(_qs(123), path=path)
    new = human_sample.build_sample(_qs(123) + _qs(50, start=1000), path=path)
    assert set(old["ids"]) <= set(new["ids"])
    assert new["rate"] == old["rate"]
    assert new["seed"] == old["seed"]


def test_raising_rate_keeps_old_members(tmp_path):
    path = str(tmp_path / "sample.json")
    qs = _qs(200)
    old = human_sample.build_sample(qs, path=path)
    new = human_sample.build_sample(qs, path=path, rate=old["rate"] + 0.2)
    assert set(old["ids"]) < set(new["ids"])
    assert new["rate"] == old["rate"] + 0.2


def test_lowering_rate_refused(tmp_path):
    path = str(tmp_path / "sample.json")
    old = human_sample.build_sample(_qs(200), path=path)
    with pytest.raises(SystemExit):
        human_sample.build_sample(_qs(200), path=path, rate=old["rate"] / 2)


def test_refusal_questions_never_sampled(tmp_path):
    path = str(tmp_path / "sample.json")
    qs = _qs(100) + _qs(100, start=500, status=["out_of_scope"])
    out = human_sample.build_sample(qs, path=path, rate=1.0)
    assert out["ids"]
    assert not any(i >= "q500" for i in out["ids"])
    assert json.load(open(path)) == out


def test_rebuild_keeps_saved_ids_missing_from_this_checkout(tmp_path):
    path = str(tmp_path / "sample.json")
    full = _qs(40) + [{"id": "r01", "question": "x"}, {"id": "r02", "question": "x"}]
    old = human_sample.build_sample(full, path=path, rate=1.0)
    relabeled = [dict(q, expected_status="ambiguous") if q["id"] == "q000" else q for q in _qs(40)]
    new = human_sample.build_sample(relabeled + _qs(1, start=900), path=path)
    assert new["ids"][:len(old["ids"])] == old["ids"]
    assert new["ids"][-1] == "q900"


def test_ids_sorted_by_sample_order(tmp_path):
    out = human_sample.build_sample(_qs(60), path=str(tmp_path / "s.json"))
    orders = [human_sample.sample_order(i, out["seed"]) for i in out["ids"]]
    assert orders == sorted(orders)


def test_rubric_text_has_every_level():
    text = rubric.rubric_text()
    lines = text.splitlines()
    for name in ("Faithfulness", "Relevance"):
        for level in (0, 1, 2):
            assert any(l.strip().startswith(f"- {level}") for l in lines), (name, level)
    assert rubric.CITATION in text
    assert rubric.EVIDENCE in text
    for d in (rubric.FAITHFULNESS, rubric.RELEVANCE):
        assert sorted(d) == [0, 1, 2]
        for v in d.values():
            assert v in text
