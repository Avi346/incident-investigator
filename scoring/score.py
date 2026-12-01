import pandas as pd

LABELS = "data/cases.parquet"


def load_labels():
    return pd.read_parquet(LABELS).set_index("case_id")


def score(rankings):
    labels = load_labels()
    hits = {k: [] for k in range(1, 6)}
    for case_id, ranks in rankings.items():
        answer = labels.loc[case_id, "root_cause_service"]
        for k in hits:
            hits[k].append(answer in ranks[:k])

    result = {f"AC@{k}": sum(h) / len(h) for k, h in hits.items()}
    result["Avg@5"] = sum(result[f"AC@{k}"] for k in range(1, 6)) / 5
    result["cases"] = len(rankings)
    return result
