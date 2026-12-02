import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import duckdb
import pandas as pd

from investigator.agents import l0, m2, m3, s1, s2, s3, s4

METHODS = {"l0": l0.run, "s1": s1.run, "s2": s2.run, "s3": s3.run, "s4": s4.run, "m2": m2.run, "m3": m3.run}
con = duckdb.connect("data/evidence.duckdb", read_only=True)
write_lock = threading.Lock()


def done_cases(path):
    if not os.path.exists(path):
        return set()
    return {json.loads(line)["case_id"] for line in open(path)}


def run_one(method, case_id, path):
    start = time.time()
    try:
        out = METHODS[method](con.cursor(), case_id)
    except Exception as e:
        print(case_id, "FAILED", e)
        return
    diagnosis = out["diagnosis"]
    out["ranks"] = diagnosis["ranked_services"] if diagnosis else []
    insufficient = "evaluation" in out and not out["evaluation"]["sufficient"]
    out["abstain"] = diagnosis is None or diagnosis["abstain"] or insufficient
    out["seconds"] = round(time.time() - start)
    with write_lock:
        if case_id in done_cases(path):
            return
        with open(path, "a") as f:
            f.write(json.dumps(out) + "\n")
    print(case_id, out["ranks"][:3], "error" if out["error"] else "", f"{out['seconds']}s", flush=True)


if __name__ == "__main__":
    split, method = sys.argv[1], sys.argv[2]
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 10
    path = f"results/{method}_{split}.jsonl"
    os.makedirs("results", exist_ok=True)

    cases = pd.read_parquet("data/case_list.parquet")
    todo = [c for c in cases[cases.split == split].case_id if c not in done_cases(path)]
    print(len(todo), "cases to run")
    with ThreadPoolExecutor(workers) as pool:
        for case_id in todo:
            pool.submit(run_one, method, case_id, path)
