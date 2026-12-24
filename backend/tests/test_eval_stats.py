import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "rag", "eval"))

from eval_stats import (
    bootstrap_ci, paired_diff, mcnemar_exact, cohen_kappa, exact_agreement,
    ppi_mean, bootstrap_stat_ci,
)


def test_bootstrap_constant(): assert bootstrap_ci([1, 1, 1, 1]) == {"mean": 1, "lo": 1, "hi": 1, "n": 4}
def test_bootstrap_empty(): assert bootstrap_ci([]) is None
def test_bootstrap_width():
    r = bootstrap_ci([0, 1] * 50); assert r["mean"] == 0.5 and r["lo"] < 0.5 < r["hi"] and 0.15 < r["hi"] - r["lo"] < 0.25
def test_bootstrap_deterministic(): assert bootstrap_ci([0, 1, 1], seed=3) == bootstrap_ci([0, 1, 1], seed=3)
def test_paired_shared_keys_only():
    r = paired_diff({"a": 0, "b": 1, "c": 1}, {"a": 1, "b": 1, "d": 0}); assert r["n"] == 2 and r["mean_diff"] == 0.5
def test_paired_none(): assert paired_diff({"a": 1}, {"b": 1}) is None
def test_mcnemar_one_way_six(): assert abs(mcnemar_exact({str(i): False for i in range(6)}, {str(i): True for i in range(6)})["p"] - 0.03125) < 1e-9
def test_mcnemar_no_discordant(): assert mcnemar_exact({"1": True}, {"1": True}) == {"a_only": 0, "b_only": 0, "p": 1.0}
def test_kappa_unweighted(): assert abs(cohen_kappa([1, 1, 0, 0], [1, 0, 0, 0], [0, 1]) - 0.5) < 1e-9
def test_kappa_quadratic(): assert abs(cohen_kappa([0, 1, 2], [0, 2, 2], [0, 1, 2], "quadratic") - 0.8) < 1e-9
def test_kappa_degenerate(): assert cohen_kappa([2, 2], [2, 2], [0, 1, 2]) is None
def test_agreement(): assert exact_agreement([0, 1, 2, 2], [0, 1, 1, 2]) == 0.75
def test_ppi_correction():
    r = ppi_mean([1, 1, 1, 1], [1, 0], [1, 1]); assert r["estimate"] == 0.5 and abs((r["hi"] - r["lo"]) - 2 * 1.959964 * 0.5) < 1e-6
def test_ppi_perfect_judge():
    r = ppi_mean([0, 1, 0, 1], [0, 1], [0, 1]); assert r["estimate"] == 0.5 and abs((r["hi"] - r["lo"]) - 2 * 1.959964 * (1 / 3 / 4) ** 0.5) < 1e-6
def test_ppi_too_few_humans(): assert ppi_mean([1, 0], [1], [1]) is None


def test_stat_ci_agreement():
    x = [0, 1, 2, 1, 0]
    assert bootstrap_stat_ci(x, list(x), exact_agreement) == {"value": 1.0, "lo": 1.0, "hi": 1.0, "n": 5}
def test_stat_ci_empty(): assert bootstrap_stat_ci([], [], exact_agreement) is None
def test_stat_ci_deterministic_seed():
    x, y = [0, 1, 1, 0, 1, 0], [0, 1, 0, 0, 1, 1]
    r = bootstrap_stat_ci(x, y, exact_agreement, iters=500, seed=7)
    assert r == bootstrap_stat_ci(x, y, exact_agreement, iters=500, seed=7)
    assert abs(r["value"] - 4 / 6) < 1e-9 and r["lo"] <= r["value"] <= r["hi"] and r["n"] == 6
def test_stat_ci_skips_none_resamples():
    k = lambda a, b: cohen_kappa(a, b, [0, 1])
    r = bootstrap_stat_ci([0, 1, 1, 0, 1], [0, 1, 0, 0, 1], k, iters=200)
    assert r["lo"] is not None and r["hi"] is not None
