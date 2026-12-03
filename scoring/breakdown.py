import json
import os
import sys
from collections import Counter

import pandas as pd

from scoring.score import load_labels

METHODS = ["baro", "mmbaro", "l0", "s1", "s2", "s3", "s4", "m2", "m3"]


def failure(ranks, answer):
    if not ranks:
        return "no answer"
    if ranks[0] == answer:
        return "correct"
    if answer in ranks[1:3]:
        return "right service in 2nd-3rd place"
    return "right service not in top 3"


if __name__ == "__main__":
    split = sys.argv[1]
    if split != "dev" and not os.path.exists("PREREGISTRATION.md"):
        sys.exit("Test results are scored only after the freeze (PREREGISTRATION.md).")
    labels = load_labels()
    per_fault, outcomes, wrong_picks, routed = {}, {}, {}, None

    for method in METHODS:
        path = f"results/{method}_{split}.jsonl"
        if not os.path.exists(path):
            continue
        runs = [json.loads(line) for line in open(path)]
        rows = []
        for run in runs:
            answer = labels.loc[run["case_id"], "root_cause_service"]
            ranks = run["ranks"] or []
            rows.append({"fault": labels.loc[run["case_id"], "fault"], "correct": bool(ranks) and ranks[0] == answer,
                         "outcome": failure(ranks, answer), "first": ranks[0] if ranks else None})
        rows = pd.DataFrame(rows)
        per_fault[method] = rows.groupby("fault").correct.mean()
        outcomes[method] = rows.outcome.value_counts()
        wrong_picks[method] = Counter(rows.first[~rows.correct & rows.first.notna()]).most_common(3)
        if method == "m3":
            routed = sum(run.get("routed_to_logs", False) for run in runs) / len(runs)

    print("AC@1 by fault type")
    print(pd.DataFrame(per_fault).round(2).to_string())
    print("\nWhat happened in each case")
    print(pd.DataFrame(outcomes).fillna(0).astype(int).to_string())
    print("\nMost common wrong first picks")
    for method, picks in wrong_picks.items():
        print(f"{method:7}", picks)
    if routed is not None:
        print(f"\nM3 asked the logs specialist in {routed:.0%} of cases")
