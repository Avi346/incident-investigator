from investigator.agents.common import MODEL
from investigator.agents.m2 import coordinate, specialist
from investigator.evaluators.rules import evaluate as rule_evaluate

ROUTE_CONFIDENCE = 0.7


def run(con, case_id, model=MODEL, evaluate=rule_evaluate):
    first = specialist(con, case_id, model, "telemetry")
    if first["diagnosis"]:
        result = evaluate(con, case_id, first["diagnosis"], first["messages"])
        if result["sufficient"] and result["confidence"] >= ROUTE_CONFIDENCE:
            first["evaluation"] = {"confidence": result["confidence"], "sufficient": True,
                                   "victim_of": result["victim_of"],
                                   "verdicts": [v["verdict"] for v in result["claims"]],
                                   "reasons": [v["reason"] for v in result["claims"]]}
            first["judge_tokens"] = result.get("judge_tokens", 0)
            first["routed_to_logs"] = False
            return first

    suspects = first["diagnosis"]["ranked_services"][:2] if first["diagnosis"] else []
    question = (f"The telemetry specialist suspects {' and '.join(suspects)}. Check these services for new or changed "
                f"logs after minute 0. ") if suspects else ""
    second = specialist(con, case_id, model, "logs", question)
    out = coordinate(con, case_id, model, evaluate, {"telemetry": first, "logs": second})
    out["routed_to_logs"] = True
    return out
