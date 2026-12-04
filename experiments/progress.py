import datetime
import json
import os
import sys
import time

import pandas as pd

METHODS = ["l0", "s1", "s2", "s3", "s4", "m2", "m3", "baro", "mmbaro"]

cases = pd.read_parquet("data/case_list.parquet")
splits = sys.argv[1:] or ["test_a", "test_b"]

for split in splits:
    total = (cases.split == split).sum()
    print(f"== {split} ({total} cases)")
    for method in METHODS:
        path = f"results/{method}_{split}.jsonl"
        if not os.path.exists(path):
            continue
        done = sum(1 for _ in open(path))
        minutes = (time.time() - os.path.getmtime(path)) / 60
        bar = "#" * (done * 20 // total)
        print(f"{method:7} {done:3}/{total} {bar:20} last case {minutes:.0f} min ago")

usage = json.load(open("data/llm_usage.json")).get(str(datetime.date.today()), {})
print("== API use today (own counter)")
for provider, numbers in usage.items():
    print(f"{provider:7} {numbers['requests']} requests, {numbers['tokens']:,} tokens")
