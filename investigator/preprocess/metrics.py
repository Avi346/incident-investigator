import os

import pandas as pd

CASES_DIR = "data/cases"
KINDS = {
    "cpu": "cpu",
    "mem": "mem",
    "diskio": "disk",
    "socket": "socket",
    "latency-50": "latency",
    "latency-90": "latency",
    "error": "error",
}


def split_name(metric):
    service, suffix = metric.split("_", 1)
    return service, KINDS.get(suffix, "other")


def baseline_stats(long):
    before = long[long.minute < 0]
    stats = before.groupby("metric").value.agg(["median", "std"])
    deviation = (before.value - before.metric.map(stats["median"])).abs()
    stats["scale"] = 1.4826 * deviation.groupby(before.metric).median()

    stats["scale"] = stats.scale.where(stats.scale > 0, stats["std"])
    stats["scale"] = stats.scale.where(stats.scale > 0, 1.0)
    return stats


def minute_zscores(case_id):
    metrics = pd.read_parquet(f"{CASES_DIR}/{case_id}/metrics.parquet")
    inject = int(open(f"{CASES_DIR}/{case_id}/inject_time.txt").read())

    metrics["minute"] = (metrics.pop("time") - inject) // 60
    long = metrics.melt(id_vars="minute", var_name="metric").dropna()
    long = long[long.minute.between(-12, 11)]

    stats = baseline_stats(long)
    table = long.groupby(["metric", "minute"], as_index=False).value.mean()
    median = table.metric.map(stats["median"])
    scale = table.metric.map(stats["scale"])
    table["z"] = ((table.value - median) / scale).clip(-100, 100)
    return table


def process_all():
    tables = []
    for case_id in sorted(os.listdir(CASES_DIR)):
        table = minute_zscores(case_id)
        table.insert(0, "case_id", case_id)
        tables.append(table)

    result = pd.concat(tables, ignore_index=True)
    names = result.metric.drop_duplicates()
    parts = pd.DataFrame([split_name(m) for m in names], index=names, columns=["service", "kind"])
    result = result.join(parts, on="metric")

    os.makedirs("data/processed", exist_ok=True)
    result.to_parquet("data/processed/metrics.parquet", index=False)
    return result


if __name__ == "__main__":
    result = process_all()
    print(result.shape)
    print(result.head())
    print(result.drop_duplicates("metric").kind.value_counts())
