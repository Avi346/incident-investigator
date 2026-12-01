import os
import re

import pandas as pd
from drain3 import TemplateMiner

CASES_DIR = "data/cases"
HAS_DIGIT = re.compile(r"\S*\d\S*")
ERROR_WORDS = re.compile(r"error|exception|fail|fatal|severe", re.IGNORECASE)
WARN_WORDS = re.compile(r"warn", re.IGNORECASE)


def mask(message):
    return HAS_DIGIT.sub("<*>", message)


def mine_templates(messages):
    miner = TemplateMiner()
    cluster_of = {}
    for message in messages.unique():
        cluster_of[message] = miner.add_log_message(message)["cluster_id"]
    templates = {c.cluster_id: c.get_template() for c in miner.drain.clusters}
    return cluster_of, templates


def level_of(template):
    if ERROR_WORDS.search(template):
        return "error"
    if WARN_WORDS.search(template):
        return "warn"
    return "info"


def template_counts(case_id):
    logs = pd.read_parquet(f"{CASES_DIR}/{case_id}/logs.parquet")
    inject = int(open(f"{CASES_DIR}/{case_id}/inject_time.txt").read())

    masked = logs.message.fillna("").map(mask)
    cluster_of, templates = mine_templates(masked)

    logs["template_id"] = masked.map(cluster_of)
    logs["minute"] = (logs.timestamp - inject) // 60
    logs = logs[logs.minute.between(-12, 11)]

    counts = logs.groupby(["container_name", "template_id", "minute"]).size().reset_index(name="count")
    counts = counts.rename(columns={"container_name": "service"})
    counts["template"] = counts.template_id.map(templates)
    counts["level"] = counts.template.map(level_of)
    counts["template_id"] = "t" + counts.template_id.astype(str)

    examples = logs.groupby(["container_name", "template_id"]).head(3)
    examples = examples.rename(columns={"container_name": "service"})[["service", "template_id", "minute", "message"]]
    examples["template_id"] = "t" + examples.template_id.astype(str)
    return counts, examples


def process_all():
    all_counts, all_examples = [], []
    for case_id in sorted(os.listdir(CASES_DIR)):
        if not os.path.exists(f"{CASES_DIR}/{case_id}/logs.parquet"):
            continue
        counts, examples = template_counts(case_id)
        counts.insert(0, "case_id", case_id)
        examples.insert(0, "case_id", case_id)
        all_counts.append(counts)
        all_examples.append(examples)

    os.makedirs("data/processed", exist_ok=True)
    counts = pd.concat(all_counts, ignore_index=True)
    counts.to_parquet("data/processed/logs.parquet", index=False)
    pd.concat(all_examples, ignore_index=True).to_parquet("data/processed/log_examples.parquet", index=False)
    return counts


if __name__ == "__main__":
    counts = process_all()
    print(counts.shape, counts.case_id.nunique(), "cases")
    print(counts.level.value_counts())
