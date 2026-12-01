import os

import pandas as pd

CASES_DIR = "data/cases"
RENAME = {"frontendservice": "frontend"}


def edges_per_minute(case_id):
    columns = ["spanID", "parentSpanID", "serviceName", "startTime", "duration", "statusCode"]
    spans = pd.read_parquet(f"{CASES_DIR}/{case_id}/traces.parquet", columns=columns)
    inject = int(open(f"{CASES_DIR}/{case_id}/inject_time.txt").read())
    spans["serviceName"] = spans.serviceName.replace(RENAME)

    parents = spans[["spanID", "serviceName"]].rename(columns={"spanID": "parentSpanID", "serviceName": "caller"})
    calls = spans.merge(parents, on="parentSpanID").rename(columns={"serviceName": "callee"})
    calls = calls[calls.caller != calls.callee]

    calls["minute"] = (calls.startTime // 1_000_000 - inject) // 60
    calls = calls[calls.minute.between(-12, 11)]
    calls["error"] = calls.statusCode.fillna(0) != 0
    calls["latency_ms"] = calls.duration.astype(float) / 1000

    return calls.groupby(["caller", "callee", "minute"]).agg(
        calls=("latency_ms", "size"),
        p50_ms=("latency_ms", "median"),
        p95_ms=("latency_ms", lambda x: x.quantile(0.95)),
        error_rate=("error", "mean"),
    ).reset_index()


def robust_z(values, minutes):
    values = values.astype(float)
    before = values[minutes < 0]
    median = before.median()
    scale = 1.4826 * (before - median).abs().median()
    if not scale > 0:
        scale = before.std()
    if not scale > 0:
        scale = 1.0
    return ((values - median) / scale).clip(-100, 100)


def add_zscores(edges):
    groups = edges.groupby(["caller", "callee"], group_keys=False)
    for stat in ["calls", "p50_ms", "p95_ms", "error_rate"]:
        edges[stat.replace("_ms", "") + "_z"] = groups.apply(lambda g: robust_z(g[stat], g.minute))
    return edges


def process_all():
    tables = []
    for case_id in sorted(os.listdir(CASES_DIR)):
        edges = add_zscores(edges_per_minute(case_id))
        edges.insert(0, "case_id", case_id)
        tables.append(edges)

    os.makedirs("data/processed", exist_ok=True)
    result = pd.concat(tables, ignore_index=True)
    result.to_parquet("data/processed/edges.parquet", index=False)
    return result


if __name__ == "__main__":
    result = process_all()
    print(result.shape, result.case_id.nunique(), "cases")
    print(result.groupby("case_id")[["caller", "callee"]].apply(lambda g: len(g.drop_duplicates())).describe().round(1))
