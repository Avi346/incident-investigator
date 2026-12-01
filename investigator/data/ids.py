import os
import random
import shutil

import pandas as pd

from investigator.data.download import pick_cases


def split_of(row):
    if row.dataset == "RE2-TT":
        return "test_b"
    if row.repetition == 1:
        return "dev"
    return "test_a"


def assign_ids(cases):
    cases = cases.copy()
    rng = random.Random(42)
    ids = rng.sample(range(10000, 99999), len(cases))
    cases["case_id"] = [f"c{i}" for i in ids]
    cases["split"] = cases.apply(split_of, axis=1)
    return cases


def save(cases):
    labels = cases[["case_id", "case", "dataset", "split", "root_cause_service", "fault", "repetition", "inject_time"]]
    labels.to_parquet("data/cases.parquet", index=False)
    cases[["case_id", "split"]].to_parquet("data/case_list.parquet", index=False)

    os.makedirs("data/cases", exist_ok=True)
    for row in cases.itertuples():
        shutil.move(f"data/raw/{row.case}", f"data/cases/{row.case_id}")


if __name__ == "__main__":
    if os.path.exists("data/cases.parquet"):
        print("IDs already assigned, skipping")
    else:
        cases = assign_ids(pick_cases(pd.read_parquet("data/raw/cases.parquet")))
        save(cases)
        print(cases.groupby("split").size())
