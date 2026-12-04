import json
import os
import sys

import numpy as np
import pandas as pd
from RCAEval.benchmark.scoring import to_service
from RCAEval.convert.derive import log_series, trace_series
from RCAEval.e2e.baro import baro, mmbaro
from RCAEval.io.time_series import preprocess

CASES_DIR = "data/cases"


def to_services(metric_ranks):
    services = []
    for metric in metric_ranks:
        service = to_service(metric)
        if service not in services:
            services.append(service)
    return services


def prepare(metrics, inject):
    # same steps as RCAEval's main.py
    data = metrics.loc[:, ~metrics.columns.str.endswith("_latency-50")]
    data = data.replace([np.inf, -np.inf], np.nan).ffill().fillna(0)
    before = data[data.time < inject].tail(600)
    after = data[data.time >= inject].head(600)
    data = pd.concat([before, after], ignore_index=True)
    return data.rename(columns=lambda c: c.replace("_latency-90", "_latency"))


def window(table, inject, rows):
    before = table[table.time < inject].tail(rows)
    after = table[table.time >= inject].head(rows)
    return pd.concat([before, after], ignore_index=True)


def multi_source_data(case_id, metrics, inject):
    traces = pd.read_parquet(f"{CASES_DIR}/{case_id}/traces.parquet")
    traces["duration"] = traces.duration.astype(float)
    trace_err, trace_lat = trace_series(traces, inject)

    logs_path = f"{CASES_DIR}/{case_id}/logs.parquet"
    if os.path.exists(logs_path):
        logs = pd.read_parquet(logs_path)
        logs["timestamp"] = logs.timestamp * 1_000_000_000
        logts = log_series(logs)[0]
    else:
        logts = trace_err[["time"]]

    return {
        "metric": metrics,
        "logts": window(logts, inject, 40),
        "tracets_err": window(trace_err, inject, 40),
        "tracets_lat": window(trace_lat, inject, 40),
    }


def run_case(case_id, method):
    metrics = pd.read_parquet(f"{CASES_DIR}/{case_id}/metrics.parquet")
    inject = int(open(f"{CASES_DIR}/{case_id}/inject_time.txt").read())
    data = prepare(metrics, inject)
    n_services = len({to_service(c) for c in preprocess(data.copy(), dataset="re2").columns})

    if method == "baro":
        output = baro(data, inject_time=inject, dataset="re2", dk_select_useful=False)
    else:
        system = "re2-tt" if any(c.startswith("ts-") for c in data.columns) else "re2-ob"
        output = mmbaro(multi_source_data(case_id, data, inject), inject_time=inject, dataset=system, dk_select_useful=False)
    return output["ranks"], n_services


if __name__ == "__main__":
    split, method = sys.argv[1], sys.argv[2]
    cases = pd.read_parquet("data/case_list.parquet")
    os.makedirs("results", exist_ok=True)

    with open(f"results/{method}_{split}.jsonl", "w") as f:
        for case_id in cases[cases.split == split].case_id:
            try:
                metric_ranks, n_services = run_case(case_id, method)
            except ValueError as error:
                print(case_id, "FAILED", error)
                metric_ranks, n_services = [], 0
            row = {
                "case_id": case_id,
                "ranks": to_services(metric_ranks),
                "metric_ranks": metric_ranks[:10],
                "n_services": n_services,
            }
            f.write(json.dumps(row) + "\n")
            print(case_id, row["ranks"][:3])
