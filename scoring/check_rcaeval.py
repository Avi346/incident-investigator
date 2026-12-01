import json
import sys

from RCAEval.benchmark.evaluation import Evaluator
from RCAEval.benchmark.scoring import service_ranks
from RCAEval.classes.graph import Node

from scoring.score import load_labels, score


def rcaeval_score(rows):
    labels = load_labels()
    evaluator = Evaluator()
    for row in rows:
        answer = Node(labels.loc[row["case_id"], "root_cause_service"], "unknown")
        evaluator.add_case(service_ranks(row["metric_ranks"]), answer, n_candidates=row["n_services"])
    result = {f"AC@{k}": evaluator.accuracy_service(k) for k in range(1, 6)}
    result["Avg@5"] = evaluator.average_service(5)
    result["Chance Avg@5"] = evaluator.chance_average(5)
    return result


if __name__ == "__main__":
    rows = [json.loads(line) for line in open(sys.argv[1])]
    ours = score({row["case_id"]: row["ranks"] for row in rows})
    theirs = rcaeval_score(rows)
    for key, value in theirs.items():
        print(f"{key:13s} ours={ours.get(key, float('nan')):.3f}  rcaeval={value:.3f}")
