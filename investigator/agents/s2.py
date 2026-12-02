import json

from investigator.agents import s1
from investigator.agents.common import MODEL
from investigator.evaluators.rules import evaluate as rule_evaluate

TEMPLATES = {
    "C1_not_found": "{id} was not returned by any tool in this run. Only cite ids copied from tool results.",
    "C2_wrong_service": "{id} does not belong to {service}.",
    "C3_no_real_change": "{id} does not show a real change in the direction you claim (needs |z| >= 3, or a log rate at least doubled or halved).",
    "C4_wrong_time": "{id} started changing before the alert, so it cannot be caused by this incident.",
    "C5_no_path": "The claim about {service} names a service that {service} does not call or get called by.",
    "no_evidence": "The claim about {service} cites no evidence ids.",
}
VICTIM = "{top} calls {victim}, which became anomalous earlier and more strongly. Check whether {top} is only a victim of {victim}."
THIN = "The evidence for {top} is thin. Find a second kind of signal (metrics, logs or traces) or stronger evidence, or set abstain to true."
JUDGED = 'The claim "{statement}" about {service} is {verdict} by its evidence (reason: {reason}).'
ASK = "\nFix or remove these claims, then give the full JSON answer again."


def problems(diagnosis, result):
    lines = []
    for claim, verdict in zip(diagnosis["claims"], result["claims"]):
        for evidence_id, reason in verdict["failures"]:
            lines.append(TEMPLATES[reason].format(id=evidence_id, service=claim["service"]))
        if not verdict["failures"] and verdict["verdict"] != "supported":
            lines.append(JUDGED.format(statement=claim["statement"][:100], service=claim["service"],
                                       verdict=verdict["verdict"], reason=verdict["reason"]))
    top = diagnosis["ranked_services"][0]
    if result["victim_of"]:
        lines.append(VICTIM.format(top=top, victim=result["victim_of"]))
    elif not result["sufficient"]:
        lines.append(THIN.format(top=top))
    return lines


def run(con, case_id, model=MODEL, evaluate=rule_evaluate, context=(), **options):
    costs = {}

    def checked(diagnosis, messages):
        result = evaluate(con, case_id, diagnosis, list(context) + messages)
        costs[json.dumps(diagnosis, sort_keys=True)] = result.get("judge_tokens", 0)
        return result

    def review(con, case_id, diagnosis, messages):
        diagnosis = diagnosis.model_dump()
        lines = problems(diagnosis, checked(diagnosis, messages))
        return "Checks on your answer found problems:\n- " + "\n- ".join(lines) + ASK if lines else None

    out = s1.run(con, case_id, model, review=review, **options)
    if out["diagnosis"]:
        result = checked(out["diagnosis"], out["messages"])
        out["evaluation"] = {"confidence": result["confidence"], "sufficient": result["sufficient"],
                             "victim_of": result["victim_of"],
                             "verdicts": [v["verdict"] for v in result["claims"]],
                             "reasons": [v["reason"] for v in result["claims"]]}
    out["judge_tokens"] = sum(costs.values())
    return out
