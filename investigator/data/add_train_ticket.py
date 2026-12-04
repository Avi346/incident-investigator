import random
import shutil
import sys

import pandas as pd

from investigator.data.download import download_cases

STAGED = "data/new_train_ticket.parquet"


def merge():
    labels = pd.concat([pd.read_parquet("data/cases.parquet"), pd.read_parquet(STAGED)], ignore_index=True)
    labels.to_parquet("data/cases.parquet", index=False)
    labels[["case_id", "split"]].to_parquet("data/case_list.parquet", index=False)
    print(labels.split.value_counts())


if __name__ == "__main__":
    if "--merge" in sys.argv:
        merge()
        sys.exit()
    index = pd.read_parquet("data/raw/cases.parquet")
    labels = pd.read_parquet("data/cases.parquet")
    new = index[(index.dataset == "RE2-TT") & (index.repetition > 1) & ~index.case.isin(labels.case)].copy()
    print(len(new), "new cases")
    download_cases(new.case)

    rng = random.Random(43)
    used = set(labels.case_id)
    free = [f"c{i}" for i in rng.sample(range(10000, 99999), 1000) if f"c{i}" not in used]
    new["case_id"] = free[:len(new)]
    new["split"] = "test_b"

    for row in new.itertuples():
        shutil.move(f"data/raw/{row.case}", f"data/cases/{row.case_id}")
    new[labels.columns].to_parquet(STAGED, index=False)
    print("staged", len(new), "cases; run with --merge after the current Test B runs finish")
