import json
import sys

import pandas as pd

from scoring.score import score

if __name__ == "__main__":
    for path in sys.argv[1:]:
        rows = pd.DataFrame([json.loads(line) for line in open(path)])
        result = score(dict(zip(rows.case_id, rows.ranks)))
        if "diagnosis" in rows:
            result["valid"] = rows.diagnosis.notna().mean()
            result["abstain"] = rows.abstain.mean() if "abstain" in rows else rows.diagnosis.map(lambda d: bool(d and d["abstain"])).mean()
            for column in ["llm_calls", "tool_calls", "tokens", "seconds"]:
                result[column] = rows[column].mean()
        print(path, {k: round(v, 3) for k, v in result.items()})
