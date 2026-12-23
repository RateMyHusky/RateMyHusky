"""Exports answered eval records as judge packets for Claude subagents (see judge_prompt.md).

prompt_sha() hashes only the judge-prompt part of judge_prompt.md (the text after the
separator line, not the controller header) plus the rubric, so header edits don't change it.

Run: python backend/rag/eval/judge_export.py --run <name> [--batch-size N] | --print-prompt"""
import os, sys, json, hashlib, argparse

EVAL_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EVAL_DIR)
from eval_common import RUNS_DIR, load_json, save_json_atomic, expects_answer, is_gradable
from rubric import rubric_text
from run_generation_eval import _CITATION_RE

PROMPT_PATH = os.path.join(EVAL_DIR, "judge_prompt.md")
SEPARATOR = "=== JUDGE PROMPT BEGINS"


def _judge_part():
    with open(PROMPT_PATH, encoding="utf-8") as f:
        text = f.read()
    _head, sep, rest = text.partition(SEPARATOR)
    if not sep:
        sys.exit(f"{PROMPT_PATH} has no '{SEPARATOR}' separator line")
    return rest.split("\n", 1)[1]


def filled_prompt():
    return _judge_part().replace("{rubric}", rubric_text())


def prompt_sha():
    return hashlib.sha256((_judge_part() + rubric_text()).encode("utf-8")).hexdigest()[:16]


def packet_cited(record):
    nums = {int(n) for n in _CITATION_RE.findall(record.get("answer") or "")}
    nums |= set(record.get("cited") or [])
    have = {s["n"] for s in record.get("sources") or []}
    return sorted(nums & have)


def export_packets(run_dir, batch_size=20):
    data = load_json(os.path.join(run_dir, "answers.json"), None)
    if data is None:
        sys.exit(f"no answers.json in {run_dir}")
    if not data.get("complete"):
        sys.exit("answers.json is incomplete (complete: false); finish the run before judging")
    packets = [{"question_id": r["question_id"], "answer_hash": r["answer_hash"],
                "question": r["question"], "facts": r.get("facts") or "",
                "answer": r["answer"], "cited": packet_cited(r),
                "sources": [{"n": s["n"], "body": s["body"]} for s in r["sources"]]}
               for r in data["answers"] if is_gradable(r) and expects_answer(r)]
    out_dir = os.path.join(run_dir, "judge_packets")
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for i in range(0, len(packets), batch_size):
        path = os.path.join(out_dir, f"batch_{i // batch_size + 1:02d}.json")
        save_json_atomic(path, packets[i:i + batch_size])
        paths.append(path)
    return paths


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--run")
    p.add_argument("--batch-size", type=int, default=20)
    p.add_argument("--print-prompt", action="store_true")
    a = p.parse_args()
    if a.print_prompt:
        print(filled_prompt())
    elif a.run:
        for path in export_packets(os.path.join(RUNS_DIR, a.run), a.batch_size):
            print(path)
    else:
        p.error("need --run or --print-prompt")
