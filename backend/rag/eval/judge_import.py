"""Validates the Claude judge's output files and writes runs/<run>/judge_grades.json
= {"model", "prompt_sha", "grades": {answer_hash: grade}}.

Run: python backend/rag/eval/judge_import.py --run <name> --model claude-opus-5-5"""
import os, sys, glob, json, argparse

EVAL_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EVAL_DIR)
from eval_common import RUNS_DIR, save_json_atomic
from judge_export import prompt_sha


def _fail(msg):
    sys.exit(f"judge import: {msg}")


def import_grades(run_dir, model):
    packets = {}
    for path in sorted(glob.glob(os.path.join(run_dir, "judge_packets", "*.json"))):
        with open(path, encoding="utf-8") as f:
            for p in json.load(f):
                packets[p["answer_hash"]] = p
    if not packets:
        _fail(f"no packets in {run_dir}/judge_packets; run judge_export.py first")

    grades = {}
    for path in sorted(glob.glob(os.path.join(run_dir, "judge_out", "*.json"))):
        batch = os.path.basename(path)
        with open(path, encoding="utf-8") as f:
            items = json.load(f)
        for g in items:
            qid, h = g.get("question_id"), g.get("answer_hash")
            if h not in packets:
                _fail(f"{qid}: unknown answer_hash {h!r} ({batch})")
            if h in grades:
                _fail(f"{qid}: duplicate grade ({batch})")
            for field in ("faithfulness", "relevance"):
                v = g.get(field)
                if type(v) is not int or not 0 <= v <= 2:
                    _fail(f"{qid}: {field} must be 0, 1 or 2, got {v!r} ({batch})")
            cits = g.get("citations")
            if not isinstance(cits, dict) or any(type(v) is not bool for v in cits.values()):
                _fail(f"{qid}: citations must map source number to true/false ({batch})")
            want = {str(n) for n in packets[h]["cited"]}
            if set(cits) != want:
                _fail(f"{qid}: citation verdicts {sorted(cits)} do not match cited sources "
                      f"{sorted(want)} ({batch})")
            grades[h] = {"question_id": qid, "answer_hash": h, "faithfulness": g["faithfulness"],
                         "relevance": g["relevance"], "citations": cits}
    for h, p in packets.items():
        if h not in grades:
            _fail(f"{p['question_id']}: no grade for exported packet")

    result = {"model": model, "prompt_sha": prompt_sha(), "grades": grades}
    save_json_atomic(os.path.join(run_dir, "judge_grades.json"), result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--model", required=True)
    a = p.parse_args()
    r = import_grades(os.path.join(RUNS_DIR, a.run), a.model)
    print(f"wrote judge_grades.json: {len(r['grades'])} grades, model {r['model']}")
