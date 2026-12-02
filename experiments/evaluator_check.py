import json
import sys

import duckdb
import pandas as pd

from investigator.evaluators import hybrid, judge, rules

SHEET = "labels/claims_to_label.csv"
SOURCE = "results/s1_dev.jsonl"


def scores(labels, verdicts):
    flagged = [v != "supported" for v in verdicts]
    weak = [l != "supported" for l in labels]
    hits = sum(f and w for f, w in zip(flagged, weak))
    precision = hits / sum(flagged) if any(flagged) else 0
    recall = hits / sum(weak) if any(weak) else 0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
    agree = sum(l == v for l, v in zip(labels, verdicts)) / len(labels)
    return {"flagged": sum(flagged), "precision": round(precision, 2), "recall": round(recall, 2),
            "f1": round(f1, 2), "exact_agreement": round(agree, 2)}


if __name__ == "__main__":
    use_judge = "--judge" in sys.argv
    con = duckdb.connect("data/evidence.duckdb", read_only=True)
    runs = {json.loads(l)["case_id"]: json.loads(l) for l in open(SOURCE)}
    sheet = pd.read_csv(SHEET)

    found = {"rules": {}, "judge": {}, "hybrid": {}}
    for case_id, rows in sheet.groupby("case_id"):
        run = runs[case_id]
        seen, pairs = rules.seen_ids(run["messages"]), rules.call_pairs(con, case_id)
        claims = [run["diagnosis"]["claims"][n] for n in rows.claim]
        rule_verdicts = [rules.check_claim(con, c, seen, pairs) for c in claims]
        judged = judge.judge_batch(con, run["diagnosis"]["fault_type"], claims, seen)[0] if use_judge else None
        for i, (row, claim, verdict) in enumerate(zip(rows.itertuples(), claims, rule_verdicts)):
            found["rules"][row.Index] = verdict["verdict"]
            if use_judge:
                found["judge"][row.Index] = judged[i]["verdict"]
                unclear = hybrid.unclear(claim, verdict, pairs)
                found["hybrid"][row.Index] = judged[i]["verdict"] if unclear else verdict["verdict"]

    for name, verdicts in found.items():
        if verdicts:
            order = sorted(verdicts)
            print(name, scores(list(sheet.label[order]), [verdicts[i] for i in order]))
