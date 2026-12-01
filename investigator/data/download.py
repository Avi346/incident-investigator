import pandas as pd
from huggingface_hub import hf_hub_download, snapshot_download

REPO = "phamquiluan/RCAEval"
DATA_DIR = "data/raw"


def download_index():
    path = hf_hub_download(REPO, "cases.parquet", repo_type="dataset", local_dir=DATA_DIR)
    return pd.read_parquet(path)


def pick_cases(cases):
    ob = cases[cases.dataset == "RE2-OB"]
    tt = cases[(cases.dataset == "RE2-TT") & (cases.repetition == 1)]
    return pd.concat([ob, tt])


def download_cases(names):
    patterns = [f"{name}/*" for name in names]
    snapshot_download(REPO, repo_type="dataset", allow_patterns=patterns, local_dir=DATA_DIR)


if __name__ == "__main__":
    cases = pick_cases(download_index())
    print(cases.groupby("dataset").size())
    download_cases(cases.case)
