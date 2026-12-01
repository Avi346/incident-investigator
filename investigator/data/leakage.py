import os
import re

import pandas as pd

CASES_DIR = "data/cases"
PATTERN = re.compile(r"\b(stress-ng|tc qdisc|chaos|inject|fault|root cause)", re.IGNORECASE)

# reviewed by hand: normal Spring log text, not fault injection
ALLOWED = ["with root cause", "faultConfiguringBeanFactoryPostProcessor"]


def find_hits(texts):
    hits = set()
    for text in texts:
        cleaned = text
        for phrase in ALLOWED:
            cleaned = cleaned.replace(phrase, "")
        if PATTERN.search(cleaned):
            hits.add(text)
    return sorted(hits)


def scan_logs(case_id):
    path = f"{CASES_DIR}/{case_id}/logs.parquet"
    if not os.path.exists(path):
        return []
    logs = pd.read_parquet(path, columns=["message"])
    return find_hits(logs.message.dropna().unique())


def scan_metrics(case_id):
    columns = pd.read_parquet(f"{CASES_DIR}/{case_id}/metrics.parquet").columns
    return find_hits(columns)


def scan_traces(case_id):
    names = ["serviceName", "methodName", "operationName"]
    traces = pd.read_parquet(f"{CASES_DIR}/{case_id}/traces.parquet", columns=names)
    texts = set()
    for name in names:
        texts.update(traces[name].dropna().unique())
    return find_hits(texts)


if __name__ == "__main__":
    hits = {}
    for case_id in sorted(os.listdir(CASES_DIR)):
        for scan in [scan_logs, scan_metrics, scan_traces]:
            for text in scan(case_id):
                hits.setdefault(text, []).append(case_id)

    for text, case_ids in hits.items():
        print(f"{len(case_ids):3d} cases | {text[:150]}")
    print("clean" if not hits else f"{len(hits)} suspicious texts")
