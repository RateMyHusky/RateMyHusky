"""Eval report. One run dir: every score with a 95% CI, judge agreement, PPI. Two: paired comparison.
Run: python backend/rag/eval/compare_runs.py backend/rag/eval/runs/<A> [backend/rag/eval/runs/<B>]"""
import os, sys, argparse

from eval_common import load_json, expects_answer, expected_statuses, is_answered
from eval_stats import (bootstrap_ci, paired_diff, mcnemar_exact, cohen_kappa, exact_agreement,
                        ppi_mean, bootstrap_stat_ci)
from eval_ui import HUMAN_GRADES_PATH
from human_sample import SAMPLE_PATH

METRICS = ("faithfulness", "relevance", "fully_grounded", "citation_precision")


def _flatten(run_dir):
    out = {}
    rm = load_json(os.path.join(run_dir, "retrieval_metrics.json"), None)
    if rm:
        out.update(rm["summary"])
        for mode, metrics in rm.get("by_mode", {}).items():
            for m, agg in metrics.items():
                out[f"{mode}.{m}"] = agg
    g = load_json(os.path.join(run_dir, "grades.json"), None)
    if g and g.get("summary"):
        for k, v in g["summary"].items():
            if k != "graded":
                out[f"gen.{k}"] = {"mean": v}
    return out


def diff_table(a, b, name_a, name_b):
    keys = list(a) + [k for k in b if k not in a]
    lines = [f"{'metric':32s} {name_a:>10s} {name_b:>10s} {'delta':>9s}"]
    for k in keys:
        ma, mb = a.get(k, {}).get("mean"), b.get(k, {}).get("mean")
        fa = "n/a" if ma is None else f"{ma:.4f}"
        fb = "n/a" if mb is None else f"{mb:.4f}"
        d = "" if (ma is None or mb is None) else f"{mb - ma:+.4f}"
        lines.append(f"{k:32s} {fa:>10s} {fb:>10s} {d:>9s}")
    return "\n".join(lines)


def _scores(records, grades):
    """answer_hash -> scores, for answered expected-ok records that have a grade."""
    out = {}
    for r in records:
        g = grades.get(r.get("answer_hash"))
        if g is None or not (expects_answer(r) and is_answered(r)):
            continue
        cits = g.get("citations") or {}
        out[r["answer_hash"]] = {
            "faithfulness": g["faithfulness"], "relevance": g["relevance"],
            "fully_grounded": g["faithfulness"] == 2,
            "citation_precision": sum(map(bool, cits.values())) / len(cits) if cits else None}
    return out


def per_question(answers, grades_by_hash):
    by_hash = _scores(answers, grades_by_hash)
    return {r["question_id"]: by_hash[r["answer_hash"]] for r in answers
            if r.get("answer_hash") in by_hash}


def _f(v):
    return "n/a" if v is None else f"{v:.3f}"


def _ci(label, r, key="mean", signed=False):
    if r is None:
        return f"{label} n/a (no data)"
    f = (lambda v: "n/a" if v is None else f"{v:+.3f}") if signed else _f
    return f"{label} {f(r[key])} 95% CI [{f(r['lo'])}, {f(r['hi'])}] n={r['n']}"


def _kappa(weights, cats):
    return lambda x, y: cohen_kappa(x, y, cats, weights)


def _agreement_lines(label, x, y, weights, cats):
    if not x:
        return [f"{label} agreement n/a (no hand grades)"]
    ex = bootstrap_stat_ci(x, y, exact_agreement)
    kp = bootstrap_stat_ci(x, y, _kappa(weights, cats))
    kappa_line = (_ci(f"{label} agreement kappa", kp, "value") if kp is not None
                  else f"{label} agreement kappa undefined (no variance) n={len(x)}")
    return [_ci(f"{label} agreement exact", ex, "value"), kappa_line]


def _load_graded(run_dir):
    answers = load_json(os.path.join(run_dir, "answers.json"), {})
    return answers, load_json(os.path.join(run_dir, "judge_grades.json"), None)


def _judge_lines(recs, judge, hs, hgrades):
    """Judge means, PPI and judge-vs-human agreement for one run."""
    lines = [f"judge model {judge['model']} prompt_sha {judge['prompt_sha']}"]
    js = _scores(recs, judge["grades"])
    common = [h for h in hs if h in js]
    for m in METRICS:
        conv = lambda v: None if v is None else float(v)
        jall = [conv(s[m]) for s in js.values() if s[m] is not None]
        lines.append(_ci(f"{m} judge mean", bootstrap_ci(jall) if jall else None))
        pairs = [(conv(hs[h][m]), conv(js[h][m])) for h in common
                 if hs[h][m] is not None and js[h][m] is not None]
        if not pairs:
            lines.append(f"{m} PPI n/a (no hand grades)")
            continue
        hum, jh = [p[0] for p in pairs], [p[1] for p in pairs]
        ppi = ppi_mean(jall, hum, jh)
        lines.append(_ci(f"{m} PPI", {**ppi, "n": f"{ppi['n_human']}/{ppi['n_judge']}"}, "estimate")
                     if ppi else f"{m} PPI n/a (fewer than 2 hand grades)")
        if m in ("faithfulness", "relevance"):
            lines += _agreement_lines(m, [int(v) for v in hum], [int(v) for v in jh], "quadratic", [0, 1, 2])
        elif m == "fully_grounded":
            lines += _agreement_lines(m, [int(v) for v in hum], [int(v) for v in jh], None, [0, 1])
    if not common:
        lines.append("agreement n/a (no hand grades)")
    cx, cy = [], []
    for h in common:
        for n, v in hgrades[h].get("citations", {}).items():
            jv = judge["grades"][h].get("citations", {}).get(str(n))
            if jv is not None:
                cx.append(int(bool(v))); cy.append(int(bool(jv)))
    if common:
        lines += _agreement_lines("citation verdict", cx, cy, None, [0, 1])
    return lines


def _judge_agreement_lines(run_dir, answers, judge):
    """Agreement of a run's judge with Ben's grades, for compare()."""
    recs = answers.get("answers", [])
    hgrades = load_json(HUMAN_GRADES_PATH, {"grades": {}})["grades"]
    sample = set(load_json(SAMPLE_PATH, {"ids": []})["ids"])
    hs = _scores([r for r in recs if r["question_id"] in sample], hgrades)
    common = [h for h in hs if h in _scores(recs, judge["grades"])]
    if not common:
        return [f"{os.path.basename(os.path.normpath(run_dir))} judge {judge['model']} prompt_sha "
                f"{judge['prompt_sha']}: agreement n/a (no hand grades)"]
    lines = _judge_lines(recs, judge, hs, hgrades)
    keep = [l for l in lines if "agreement" in l or l.startswith("judge model")]
    return [f"run {os.path.basename(os.path.normpath(run_dir))}"] + keep


def report(run_dir):
    answers, judge = _load_graded(run_dir)
    recs = answers.get("answers", [])
    lines = [f"run {os.path.basename(os.path.normpath(run_dir))}"]
    ok = [r for r in recs if expects_answer(r)]
    lines.append(_ci("answered rate", bootstrap_ci([float(is_answered(r)) for r in ok]) if ok else None))
    refusals = [r for r in recs if not expects_answer(r)]
    lines.append(_ci("refusal correctness", bootstrap_ci(
        [float(r.get("status") in expected_statuses(r)) for r in refusals]) if refusals else None))

    hgrades = load_json(HUMAN_GRADES_PATH, {"grades": {}})["grades"]
    sample = set(load_json(SAMPLE_PATH, {"ids": []})["ids"])
    hs = _scores([r for r in recs if r["question_id"] in sample], hgrades)
    for m in METRICS:
        hall = [float(s[m]) for s in hs.values() if s[m] is not None]
        lines.append(_ci(f"{m} human-only mean", bootstrap_ci(hall)) if hall
                     else f"{m} human-only mean n/a (no hand grades)")

    if judge is None:
        lines.append("judge n/a (no judge grades)")
    else:
        lines += _judge_lines(recs, judge, hs, hgrades)
    c = answers.get("cache", {})
    fmt = lambda d: " ".join(f"{k}={v}" for k, v in sorted(d.items())) or "none"
    lines.append(f"cache hits {fmt(c.get('hits', {}))}")
    lines.append(f"cache paid {fmt(c.get('paid', {}))}")
    for src, v in sorted(answers.get("corpus", {}).items()):
        lines.append(f"corpus {src} n={v['n']} newest={v['newest']}")
    return "\n".join(lines)


def compare(run_a, run_b):
    (ans_a, ja), (ans_b, jb) = _load_graded(run_a), _load_graded(run_b)
    lines = []
    if ans_a.get("corpus") != ans_b.get("corpus"):
        lines.append("WARNING corpus fingerprints differ between the runs; differences may come from data, not code")
    if ja and jb and (ja["model"], ja["prompt_sha"]) != (jb["model"], jb["prompt_sha"]):
        lines.append(f"WARNING judge differs: {ja['model']}/{ja['prompt_sha']} vs {jb['model']}/{jb['prompt_sha']}")
    if ja is None or jb is None:
        lines.append("judge metrics n/a (no judge grades)")
    else:
        qa = per_question(ans_a.get("answers", []), ja["grades"])
        qb = per_question(ans_b.get("answers", []), jb["grades"])
        for m in METRICS:
            a = {q: float(s[m]) for q, s in qa.items() if s[m] is not None}
            b = {q: float(s[m]) for q, s in qb.items() if s[m] is not None}
            r = paired_diff(a, b)
            lines.append(_ci(f"{m} paired diff (B - A)", r, "mean_diff", signed=True) if r
                         else f"{m} paired diff (B - A) n/a (no shared questions)")
        mc = mcnemar_exact({q: s["fully_grounded"] for q, s in qa.items()},
                           {q: s["fully_grounded"] for q, s in qb.items()})
        lines.append(f"fully_grounded McNemar a_only={mc['a_only']} b_only={mc['b_only']} p={mc['p']:.3f}")
        lines += _judge_agreement_lines(run_a, ans_a, ja) + _judge_agreement_lines(run_b, ans_b, jb)
    lines.append(diff_table(_flatten(run_a), _flatten(run_b),
                            os.path.basename(run_a)[:10], os.path.basename(run_b)[:10]))
    return "\n".join(lines)


def selftest():
    fails = []
    def check(label, cond):
        if not cond: fails.append(label)
        print(("PASS" if cond else "FAIL") + ": " + label)

    a = {"ndcg@8": {"mean": 0.80}, "recall@8_rel2": {"mean": 0.70}}
    b = {"ndcg@8": {"mean": 0.85}, "recall@8_rel2": {"mean": None}}
    t = diff_table(a, b, "old", "new")
    check("table shows both runs and delta", "ndcg@8" in t and "0.8000" in t
          and "0.8500" in t and "+0.0500" in t)
    check("None renders as n/a with no delta", "n/a" in t)

    a2 = {**a, "gen.faithfulness": {"mean": 0.82}}
    t2 = diff_table(a2, b, "old", "new")
    check("a-only key kept (union, not intersection)",
          "gen.faithfulness" in t2 and "0.8200" in t2)
    line = next(l for l in t2.splitlines() if l.startswith("gen.faithfulness"))
    check("a-only key has n/a b-value and empty delta cell",
          line.rstrip().endswith("n/a") and t2.count("+0.0500") == 1)

    print("ALL PASS" if not fails else f"{len(fails)} FAIL(s): " + ", ".join(fails))
    return 1 if fails else 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("runs", nargs="*", help="one run directory (report) or two (compare)")
    p.add_argument("--selftest", action="store_true")
    args = p.parse_args()
    if args.selftest:
        sys.exit(selftest())
    if len(args.runs) not in (1, 2):
        sys.exit("usage: compare_runs.py <run_dir_A> [<run_dir_B>]")
    print(report(args.runs[0]) if len(args.runs) == 1 else compare(*args.runs))


if __name__ == "__main__":
    main()
