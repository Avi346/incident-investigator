import json
import os
import sys

import duckdb
import pandas as pd

from investigator.agents import l0
from investigator.evaluators.rules import DOWN_WORDS, call_pairs, check_item, seen_ids
from investigator.store.evidence import resolve
from scoring.score import load_labels, score

METHODS = ["l0", "s1", "s2", "s3", "s4", "m2", "m3"]
TAUS = "results/taus.json"
MIN_COVERAGE = 0.7
WANTED = {"cpu": "resource", "mem": "resource", "disk": "resource", "socket": "resource",
          "delay": "latency", "loss": "error"}
METRIC_KIND = {"cpu": "resource", "mem": "resource", "disk": "resource", "socket": "resource",
               "latency": "latency", "error": "error"}


def kind_of(con, evidence_id, item):
    if item["kind"] == "met":
        return METRIC_KIND.get(resolve(con, evidence_id)["kind"], "other")
    if item["kind"] == "edge":
        found = resolve(con, evidence_id)
        return "error" if abs(found["peak_error_z"] or 0) > abs(found["peak_p95_z"] or 0) else "latency"
    return "error" if resolve(con, evidence_id)["level"] == "error" else "other"


def all_messages(con, run):
    if "messages" not in run:
        return [{"role": "tool", "content": json.dumps(l0.summary(con, run["case_id"]))}]
    extra = [m for messages in run.get("specialists", {}).values() for m in messages]
    return extra + run["messages"]


def case_metrics(con, run, label):
    diagnosis = run["diagnosis"]
    ranks = run["ranks"]
    row = {"case_id": run["case_id"], "correct": bool(ranks) and ranks[0] == label.root_cause_service,
           "indicator": False, "cited": 0, "valid": 0,
           "confidence": (run.get("evaluation") or {}).get("confidence", diagnosis["confidence"] if diagnosis else 0),
           "abstain": run.get("abstain", not diagnosis or diagnosis["abstain"]), "llm_calls": run["llm_calls"], "tokens": run["tokens"],
           "judge_tokens": run.get("judge_tokens", 0)}
    if not diagnosis:
        return row
    seen = seen_ids(all_messages(con, run))
    for claim in diagnosis["claims"]:
        says_down = DOWN_WORDS.search(claim["statement"]) is not None
        for evidence_id in claim["evidence_ids"]:
            reason, item = check_item(con, evidence_id, claim["service"], seen, says_down)
            row["cited"] += 1
            if reason != "ok":
                continue
            row["valid"] += 1
            if row["correct"] and claim["service"] == ranks[0] and kind_of(con, evidence_id, item) == WANTED[label.fault]:
                row["indicator"] = True
    return row


def answered(rows, tau):
    return ~rows.abstain & (rows.confidence >= tau)


def choose_tau(rows):
    for tau in sorted(rows.confidence.unique(), reverse=True):
        if answered(rows, tau).mean() >= MIN_COVERAGE:
            return float(tau)
    return 0.0


def aurc(rows):
    ordered = rows.sort_values("confidence", ascending=False)
    errors = (~ordered.correct).cumsum().values
    return float(sum(e / (k + 1) for k, e in enumerate(errors)) / len(errors))


def summary(rows, runs, tau):
    keep = answered(rows, tau)
    result = score({r["case_id"]: r["ranks"] for r in runs})
    return {
        "AC@1": result["AC@1"], "AC@3": result["AC@3"], "Avg@5": result["Avg@5"],
        "indicator_hit": rows.indicator.mean(),
        "citation_validity": rows.valid.sum() / max(rows.cited.sum(), 1),
        "citations_per_case": rows.cited.mean(),
        "tau": tau, "coverage": keep.mean(),
        "accuracy_answered": rows.correct[keep].mean() if keep.any() else 0,
        "abstention_precision": (~rows.correct[~keep]).mean() if (~keep).any() else 0,
        "aurc": aurc(rows),
        "llm_calls": rows.llm_calls.mean(), "tokens": rows.tokens.mean(), "judge_tokens": rows.judge_tokens.mean(),
        "tokens_per_correct": rows.tokens.sum() / max(rows.correct.sum(), 1),
    }


def method_rows(con, labels, path):
    runs = [json.loads(line) for line in open(path)]
    return runs, pd.DataFrame([case_metrics(con, run, labels.loc[run["case_id"]]) for run in runs])


if __name__ == "__main__":
    split = sys.argv[1]
    if split != "dev" and not os.path.exists("PREREGISTRATION.md"):
        sys.exit("Test results are scored only after the freeze (PREREGISTRATION.md).")
    con = duckdb.connect("data/evidence.duckdb", read_only=True)
    labels = load_labels()
    taus = json.load(open(TAUS)) if split != "dev" else {}
    table = {}
    for method in METHODS:
        path = f"results/{method}_{split}.jsonl"
        if not os.path.exists(path):
            continue
        runs, rows = method_rows(con, labels, path)
        tau = choose_tau(rows) if split == "dev" else taus[method]
        taus[method] = tau
        table[method] = summary(rows, runs, tau)
    if split == "dev":
        json.dump(taus, open(TAUS, "w"), indent=1)
    pd.set_option("display.width", 200)
    print(pd.DataFrame(table).T.round(3).to_string())
