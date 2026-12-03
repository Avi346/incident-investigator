import os
import sys
import time

split = sys.argv[1] if len(sys.argv) > 1 else "test_a"
total = 30 if split == "dev" else 60

for method in ["l0", "s1", "s2", "s3", "s4", "m2", "m3"]:
    path = f"results/{method}_{split}.jsonl"
    if not os.path.exists(path):
        print(f"{method:3} {0:3}/{total}")
        continue
    done = sum(1 for _ in open(path))
    minutes = (time.time() - os.path.getmtime(path)) / 60
    bar = "#" * (done * 20 // total)
    print(f"{method:3} {done:3}/{total} {bar:20} last case {minutes:.0f} min ago")
