import json

import numpy as np
import pandas as pd

from scoring.stats import DRAWS, MARGIN

CLAIMS = "results/claim_test.jsonl"
MAX_SHARE = 0.40


def f1(weak, flagged):
    hits = (weak & flagged).sum()
    if hits == 0:
        return 0.0
    precision, recall = hits / flagged.sum(), hits / weak.sum()
    return 2 * precision * recall / (precision + recall)


if __name__ == "__main__":
    table = pd.DataFrame([json.loads(line) for line in open(CLAIMS)])
    weak = (table.label != "supported").values
    names = [n for n in ["rules", "judge", "hybrid"] if n in table]
    flagged = {n: (table[n] != "supported").values for n in names}

    for n in names:
        print(f"{n:7} F1 {f1(weak, flagged[n]):.3f}")
        print("        detection by type:", table.groupby("type")[n].apply(lambda v: round((v != "supported").mean(), 2)).to_dict())

    if "judge" not in table:
        print("No judge verdicts yet: run python -m experiments.claim_test --judge")
    else:
        errors = (table.judge_reason == "judge_error").sum()
        if errors:
            print(f"WARNING: {errors} judge errors, rerun the claim test before reporting")
        best = max(["rules", "judge"], key=lambda n: f1(weak, flagged[n]))
        rng = np.random.default_rng(0)
        diffs = []
        for _ in range(DRAWS):
            pick = rng.integers(0, len(table), len(table))
            diffs.append(f1(weak[pick], flagged["hybrid"][pick]) - f1(weak[pick], flagged[best][pick]))
        diffs = np.array(diffs)
        share = table.unclear.sum() / len(table)
        print(f"Best single evaluator: {best}")
        print(f"Hybrid - {best} F1: {f1(weak, flagged['hybrid']) - f1(weak, flagged[best]):.3f}, "
              f"lower 95% bound {np.percentile(diffs, 5):.3f}, p (worse than -{MARGIN}) {(diffs <= -MARGIN).mean():.4f}")
        print(f"Claims sent to the judge: hybrid {table.unclear.sum()} of {len(table)} ({share:.0%}), "
              f"target at most {MAX_SHARE:.0%}")
