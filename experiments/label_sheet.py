import json
import os
import random

import duckdb
import pandas as pd

from investigator.evaluators.judge import evidence_rows
from investigator.evaluators.rules import seen_ids

SOURCE = "results/s1_dev.jsonl"
SHEET = "labels/claims_to_label.csv"
HOW_MANY = 40


def describe(rows):
    lines = []
    for evidence_id, found in rows.items():
        if found == "NOT FOUND":
            lines.append(f"{evidence_id}: NOT RETURNED BY A TOOL")
        else:
            lines.append(f"{evidence_id}: " + ", ".join(f"{k}={v}" for k, v in found.items()))
    return "\n".join(lines)


if __name__ == "__main__":
    con = duckdb.connect("data/evidence.duckdb", read_only=True)
    claims = []
    for line in open(SOURCE):
        run = json.loads(line)
        if not run["diagnosis"]:
            continue
        seen = seen_ids(run["messages"])
        for n, claim in enumerate(run["diagnosis"]["claims"]):
            claims.append({"case_id": run["case_id"], "claim": n, "fault_type": run["diagnosis"]["fault_type"],
                           "service": claim["service"], "statement": claim["statement"],
                           "evidence": describe(evidence_rows(con, claim, seen)), "label": "", "note": ""})

    picked = random.Random(0).sample(claims, HOW_MANY)
    os.makedirs("labels", exist_ok=True)
    pd.DataFrame(picked).to_csv(SHEET, index=False, encoding="utf-8-sig")
    print(len(claims), "claims in total,", HOW_MANY, "written to", SHEET)
