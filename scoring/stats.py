import os
import sys

import duckdb
import numpy as np
import pandas as pd
from scipy.stats import binomtest, chi2

from scoring.metrics import method_rows
from scoring.score import load_labels

MARGIN = 0.10
MIN_SAVING = 0.25
DRAWS = 10000


def mcnemar(a, b):
    only_a, only_b = int((a & ~b).sum()), int((~a & b).sum())
    if only_a + only_b == 0:
        return {"only_first": 0, "only_second": 0, "p": 1.0}
    return {"only_first": only_a, "only_second": only_b, "p": binomtest(only_a, only_a + only_b).pvalue}


def cochran_q(*columns):
    x = np.column_stack(columns).astype(int)
    k, row_sums, col_sums = x.shape[1], x.sum(axis=1), x.sum(axis=0)
    denominator = k * row_sums.sum() - (row_sums ** 2).sum()
    if denominator == 0:
        return {"q": 0.0, "p": 1.0}
    q = (k - 1) * (k * (col_sums ** 2).sum() - row_sums.sum() ** 2) / denominator
    return {"q": q, "p": chi2.sf(q, k - 1)}


def non_inferior(new, old, new_tokens, old_tokens):
    rng = np.random.default_rng(0)
    n = len(new)
    picks = rng.integers(0, n, size=(DRAWS, n))
    diffs = new[picks].mean(axis=1) - old[picks].mean(axis=1)
    savings = 1 - new_tokens[picks].sum(axis=1) / old_tokens[picks].sum(axis=1)
    return {"ac1_diff": new.mean() - old.mean(), "ac1_diff_lower_95": np.percentile(diffs, 5),
            "p_worse_than_margin": (diffs <= -MARGIN).mean(),
            "token_saving": 1 - new_tokens.sum() / old_tokens.sum(),
            "saving_ci_95": (np.percentile(savings, 2.5), np.percentile(savings, 97.5))}


def holm(pvalues):
    order = sorted(pvalues, key=pvalues.get)
    adjusted, worst = {}, 0
    for i, name in enumerate(order):
        worst = max(worst, min(1, (len(order) - i) * pvalues[name]))
        adjusted[name] = worst
    return adjusted


def load(con, labels, splits, method):
    parts = [method_rows(con, labels, f"results/{method}_{split}.jsonl")[1] for split in splits]
    return pd.concat(parts).sort_values("case_id").reset_index(drop=True)


if __name__ == "__main__":
    split, single = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "s2"
    if split != "dev" and not os.path.exists("PREREGISTRATION.md"):
        sys.exit("Test results are tested only after the freeze (PREREGISTRATION.md).")
    splits = split.split("+")
    con = duckdb.connect("data/evidence.duckdb", read_only=True)
    labels = load_labels()
    rows = {m: load(con, labels, splits, m) for m in ["s1", "s2", "s3", "s4", "m2", "m3"]
            if all(os.path.exists(f"results/{m}_{s}.jsonl") for s in splits)}
    common = set.intersection(*(set(r.case_id) for r in rows.values()))
    rows = {m: r[r.case_id.isin(common)].reset_index(drop=True) for m, r in rows.items()}
    print(len(common), "cases in every method")

    rq1 = {}
    if "s1" in rows and "s2" in rows:
        h1a = mcnemar(rows["s2"].indicator.values, rows["s1"].indicator.values)
        print("H1a S2 vs S1 indicator hit:", rows["s2"].indicator.mean(), rows["s1"].indicator.mean(), h1a)
        rq1["H1a"] = h1a["p"]
    if all(m in rows for m in ["s2", "s3", "s4"]):
        h1c = cochran_q(*(rows[m].correct.values for m in ["s2", "s3", "s4"]))
        print("H1c S2/S3/S4 AC@1:", [rows[m].correct.mean() for m in ["s2", "s3", "s4"]], h1c)
        rq1["H1c"] = h1c["p"]
    elif "s2" in rows and "s4" in rows:
        h1c = mcnemar(rows["s2"].correct.values, rows["s4"].correct.values)
        print("H1c S2 vs S4 AC@1:", rows["s2"].correct.mean(), rows["s4"].correct.mean(), h1c)
        rq1["H1c"] = h1c["p"]
    if rq1:
        print("Holm-adjusted RQ1 p-values (H1b is added from the claim test):", holm(rq1))
    if "m2" in rows and single in rows:
        print(f"H2 M2 vs {single.upper()} AC@1:", rows["m2"].correct.mean(), rows[single].correct.mean(),
              mcnemar(rows["m2"].correct.values, rows[single].correct.values))
    if "m2" in rows and "m3" in rows:
        print("H3 M3 vs M2:", non_inferior(rows["m3"].correct.values.astype(float), rows["m2"].correct.values.astype(float),
                                           rows["m3"].tokens.values.astype(float), rows["m2"].tokens.values.astype(float)))
