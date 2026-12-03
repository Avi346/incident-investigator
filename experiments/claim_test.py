import json
import random
import sys

import duckdb
import pandas as pd

from investigator.evaluators import hybrid, judge, rules

SHEET = "labels/claims_to_label.csv"
SOURCE = "results/s1_dev.jsonl"
OUT = "results/claim_test.jsonl"
PER_TYPE = 8
OTHER_FAULT = {"cpu": "loss", "mem": "delay", "disk": "loss", "socket": "delay", "delay": "cpu", "loss": "mem"}


def broken(kind, claim, fault, run, pairs):
    claim = {**claim, "evidence_ids": list(claim["evidence_ids"])}
    first = claim["evidence_ids"][0]
    head, window = first.rsplit(":", 1)
    if kind == "fake_id":
        claim["evidence_ids"][0] = head + "_x:" + window
    elif kind == "wrong_service":
        others = [s for s in run["diagnosis"]["ranked_services"] if s != claim["service"]] or ["redis"]
        claim["service"] = others[0]
    elif kind == "reversed":
        claim["statement"] = "The evidence fell sharply and dropped well below normal after the alert."
    elif kind == "outside_window":
        claim["evidence_ids"] = [e.rsplit(":", 1)[0] + ":-12--1" for e in claim["evidence_ids"]]
    elif kind == "impossible_path":
        traced = {s for pair in pairs for s in pair}
        strangers = sorted(s for s in traced if s != claim["service"]
                           and (claim["service"], s) not in pairs and (s, claim["service"]) not in pairs)
        if claim["service"] not in traced or not strangers:
            return None
        claim["statement"] += f" This was caused by {strangers[0]}."
    elif kind == "wrong_kind":
        fault = OTHER_FAULT[fault]
    return claim, fault


def build(con):
    runs = {json.loads(l)["case_id"]: json.loads(l) for l in open(SOURCE)}
    sheet = pd.read_csv(SHEET)
    items = []
    for row in sheet.itertuples():
        run = runs[row.case_id]
        items.append({"case_id": row.case_id, "type": "natural", "label": row.label,
                      "claim": run["diagnosis"]["claims"][row.claim], "fault": row.fault_type})
    good = [i for i in items if i["label"] == "supported"]
    rng = random.Random(1)
    for kind in ["fake_id", "wrong_service", "reversed", "outside_window", "impossible_path", "wrong_kind"]:
        made = 0
        for item in rng.sample(good, len(good)):
            result = broken(kind, item["claim"], item["fault"], runs[item["case_id"]], rules.call_pairs(con, item["case_id"]))
            if result:
                items.append({"case_id": item["case_id"], "type": kind, "label": "unsupported",
                              "claim": result[0], "fault": result[1]})
                made += 1
            if made == PER_TYPE:
                break
    return runs, items


if __name__ == "__main__":
    con = duckdb.connect("data/evidence.duckdb", read_only=True)
    runs, items = build(con)
    for item in items:
        run = runs[item["case_id"]]
        item["seen"] = rules.seen_ids(run["messages"]) | set(item["claim"]["evidence_ids"])
        pairs = rules.call_pairs(con, item["case_id"])
        verdict = rules.check_claim(con, item["claim"], item["seen"], pairs)
        item["rules"] = verdict["verdict"]
        item["unclear"] = hybrid.unclear(item["claim"], verdict, pairs)

    if "--judge" in sys.argv:
        groups = {}
        for item in items:
            groups.setdefault((item["case_id"], item["fault"]), []).append(item)
        for (case_id, fault), group in groups.items():
            for start in range(0, len(group), judge.BATCH):
                batch = group[start:start + judge.BATCH]
                seen = set.union(*(i["seen"] for i in batch))
                verdicts, _ = judge.judge_batch(con, fault, [i["claim"] for i in batch], seen)
                for item, verdict in zip(batch, verdicts):
                    item["judge"] = verdict["verdict"]
                    item["judge_reason"] = verdict["reason"]
                    item["hybrid"] = item["judge"] if item["unclear"] else item["rules"]

    for item in items:
        del item["seen"]
    with open(OUT, "w") as f:
        for item in items:
            f.write(json.dumps(item) + "\n")
    table = pd.DataFrame(items)
    print(table.type.value_counts().to_string())
    print(table.groupby("type").apply(lambda t: (t.rules != "supported").mean()).round(2).to_string())
