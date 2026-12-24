"""Pure statistics for the Ask RAG eval reports. Stdlib only; no I/O.

Definitions (Z = 1.959964):
- bootstrap_ci: percentile bootstrap of the mean, 2.5/97.5 percentiles over `iters`
  resamples drawn with random.Random(seed). None for an empty list.
- paired_diff: bootstrap CI of the mean of (b - a) over the keys both dicts share.
  None when no keys are shared.
- mcnemar_exact: two-sided exact binomial (p=0.5) on the discordant shared keys;
  a_only = a True and b False, b_only = the reverse; p = 1.0 with no discordant pairs.
- cohen_kappa: 1 - sum(w*observed) / sum(w*expected) over the category grid, with
  w = 1 for i != j (unweighted) or (i-j)^2/(k-1)^2 by category position (quadratic).
  None when expected disagreement is 0 or the lists are empty.
- exact_agreement: fraction of positions where x[i] == y[i]; None when empty.
- bootstrap_stat_ci: percentile bootstrap of stat(x, y) resampling paired positions;
  resamples where stat is None are skipped. None when empty or stat(x, y) is None.
- ppi_mean: prediction-powered estimate = mean(judge_all) + mean(human - judge_on_human);
  se = sqrt(var(judge_all)/N + var(human - judge_on_human)/n), sample variances (n-1);
  CI = estimate +/- Z*se. None when fewer than 2 human labels.
"""
import math
import random

Z = 1.959964


def _percentile(sorted_vals, q):
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _var(vals):
    m = sum(vals) / len(vals)
    return sum((v - m) ** 2 for v in vals) / (len(vals) - 1)


def bootstrap_ci(values, iters=10000, seed=0):
    n = len(values)
    if n == 0:
        return None
    rng = random.Random(seed)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(iters))
    return {"mean": sum(values) / n, "lo": _percentile(means, 0.025), "hi": _percentile(means, 0.975), "n": n}


def paired_diff(a, b, iters=10000, seed=0):
    keys = sorted(set(a) & set(b))
    if not keys:
        return None
    r = bootstrap_ci([b[k] - a[k] for k in keys], iters, seed)
    return {"mean_diff": r["mean"], "lo": r["lo"], "hi": r["hi"], "n": r["n"]}


def mcnemar_exact(a, b):
    keys = set(a) & set(b)
    a_only = sum(1 for k in keys if a[k] and not b[k])
    b_only = sum(1 for k in keys if b[k] and not a[k])
    n = a_only + b_only
    if n == 0:
        return {"a_only": 0, "b_only": 0, "p": 1.0}
    tail = sum(math.comb(n, i) for i in range(min(a_only, b_only) + 1)) / 2 ** n
    return {"a_only": a_only, "b_only": b_only, "p": min(1.0, 2 * tail)}


def cohen_kappa(x, y, categories, weights=None):
    n = len(x)
    if n == 0:
        return None
    k = len(categories)
    pos = {c: i for i, c in enumerate(categories)}
    obs = [[0.0] * k for _ in range(k)]
    for xi, yi in zip(x, y):
        obs[pos[xi]][pos[yi]] += 1 / n
    row = [sum(r) for r in obs]
    col = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    num = den = 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2 if weights == "quadratic" else float(i != j)
            num += w * obs[i][j]
            den += w * row[i] * col[j]
    return None if den == 0 else 1 - num / den


def exact_agreement(x, y):
    if not x:
        return None
    return sum(1 for xi, yi in zip(x, y) if xi == yi) / len(x)


def bootstrap_stat_ci(x, y, stat, iters=10000, seed=0):
    n = len(x)
    if n == 0:
        return None
    value = stat(x, y)
    if value is None:
        return None
    rng = random.Random(seed)
    vals = []
    for _ in range(iters):
        idx = [rng.randrange(n) for _ in range(n)]
        v = stat([x[i] for i in idx], [y[i] for i in idx])
        if v is not None:
            vals.append(v)
    vals.sort()
    lo = _percentile(vals, 0.025) if vals else None
    hi = _percentile(vals, 0.975) if vals else None
    return {"value": value, "lo": lo, "hi": hi, "n": n}


def ppi_mean(judge_all, human, judge_on_human):
    n = len(human)
    if n < 2 or len(judge_all) < 2:
        return None
    diffs = [h - j for h, j in zip(human, judge_on_human)]
    big_n = len(judge_all)
    est = sum(judge_all) / big_n + sum(diffs) / n
    se = math.sqrt(_var(judge_all) / big_n + _var(diffs) / n)
    return {"estimate": est, "lo": est - Z * se, "hi": est + Z * se, "n_human": n, "n_judge": big_n}
