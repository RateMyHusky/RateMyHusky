"""Seeded, append-only sample of answers for hand grading. Membership is a hash of
(seed, question id), so adding questions or raising the rate only ever adds members."""
import os, sys, json, hashlib, argparse

EVAL_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, EVAL_DIR)
from eval_common import load_questions, expects_answer, load_json, save_json_atomic

SAMPLE_PATH = os.path.join(EVAL_DIR, "human_sample.json")
DEFAULT_SEED = "rmh-2026-12-21"


def _hash(qid, seed):
    return int(hashlib.sha256(f"{seed}:{qid}".encode()).hexdigest()[:8], 16)


def in_sample(qid, seed, rate):
    return _hash(qid, seed) / 2**32 < rate


def sample_order(qid, seed):
    return _hash(qid, seed)


def build_sample(questions, path=SAMPLE_PATH, target=50, rate=None):
    answerable = [q["id"] for q in questions if expects_answer(q)]
    saved = load_json(path, None)
    if saved:
        seed = saved["seed"]
        if rate is not None and rate < saved["rate"]:
            sys.exit(f"rate {rate} is lower than the saved {saved['rate']}; "
                     "that would drop sampled questions")
        rate = saved["rate"] if rate is None else rate
    else:
        seed = DEFAULT_SEED
        rate = target / len(answerable) if rate is None else rate
    new = sorted((i for i in answerable if in_sample(i, seed, rate)),
                 key=lambda i: sample_order(i, seed))
    # Union with the saved ids: a question missing from this checkout (the local Reddit file)
    # or relabeled to a refusal stays in the sample.
    ids = list(dict.fromkeys((saved["ids"] if saved else []) + new))
    out = {"seed": seed, "rate": rate, "ids": ids}
    save_json_atomic(path, out)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--rate", type=float)
    args = ap.parse_args()
    if not args.build:
        ap.error("pass --build")
    result = build_sample(load_questions(), rate=args.rate)
    print(f"{len(result['ids'])} questions in the sample (rate {result['rate']:.4f})")
