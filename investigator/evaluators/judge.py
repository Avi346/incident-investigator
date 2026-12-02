import json

from investigator.evaluators.rules import seen_ids
from investigator.llm.client import call_groq
from investigator.store.evidence import resolve

JUDGE = "openai/gpt-oss-120b"
BATCH = 5
REASONS = ["ok", "not_found", "wrong_service", "no_change", "wrong_time", "wrong_kind", "overstated", "other"]

INSTRUCTIONS = f"""You check claims from a microservice incident investigation against the evidence they cite.
The alert fired at minute 0. Evidence fields: peak_z is a robust z-score (|z| >= 3 is a real change, sign = direction);
onset_minute is the first minute with |z| >= 3; ratio is the log rate during the incident divided by before.
"NOT FOUND" means the id was never returned by a tool or does not exist.

Each claim should give a reason to suspect its service; a true statement that something was normal does not support it.
For each claim decide:
- supported: the evidence clearly shows what the claim says, for that service, starting at or after minute 0
- partly: some of the claim is shown, or some evidence is fine and some is not
- unsupported: the evidence does not show the claim
Also check that the evidence kind fits the claimed fault: resource metrics (cpu, mem, disk, socket) for resource faults,
latency for delay, errors for loss.

Answer with only JSON: {{"verdicts": [{{"claim": 1, "verdict": "supported|partly|unsupported",
"reason": one of {REASONS}, "score": number from 0 to 1}}]}}"""


def evidence_rows(con, claim, seen):
    rows = {}
    for evidence_id in claim["evidence_ids"]:
        found = resolve(con, evidence_id) if evidence_id in seen else None
        if found is None:
            rows[evidence_id] = "NOT FOUND"
        else:
            rows[evidence_id] = {k: round(v, 2) if isinstance(v, float) else v for k, v in found.items()}
    return rows


def judge_batch(con, fault_type, claims, seen):
    lines = [f"Claimed fault type: {fault_type}"]
    for n, claim in enumerate(claims, 1):
        lines.append(f"Claim {n}: service={claim['service']}; statement={claim['statement']}; "
                     f"evidence={json.dumps(evidence_rows(con, claim, seen))}")
    messages = [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": "\n".join(lines)}]
    response = call_groq(JUDGE, messages, response_format={"type": "json_object"}, max_tokens=3000)
    try:
        found = {v["claim"]: v for v in json.loads(response["choices"][0]["message"]["content"])["verdicts"]}
    except (ValueError, KeyError, TypeError):
        found = {}
    verdicts = []
    for n in range(1, len(claims) + 1):
        v = found.get(n, {})
        verdict = v.get("verdict") if v.get("verdict") in ("supported", "partly", "unsupported") else "partly"
        verdicts.append({"verdict": verdict, "reason": v.get("reason", "judge_error"),
                         "score": float(v.get("score", 0.5)), "failures": []})
    return verdicts, response["usage"]["total_tokens"]


def best_score(claims, verdicts, service):
    scores = [v["score"] for c, v in zip(claims, verdicts) if c["service"] == service and v["verdict"] != "unsupported"]
    return max(scores, default=0)


def evaluate(con, case_id, diagnosis, messages):
    seen, claims = seen_ids(messages), diagnosis["claims"]
    verdicts, tokens, requests = [], 0, 0
    for start in range(0, len(claims), BATCH):
        batch, used = judge_batch(con, diagnosis["fault_type"], claims[start:start + BATCH], seen)
        verdicts += batch
        tokens, requests = tokens + used, requests + 1
    ranked = diagnosis["ranked_services"]
    top = best_score(claims, verdicts, ranked[0])
    second = best_score(claims, verdicts, ranked[1]) if len(ranked) > 1 else 0
    supported = any(c["service"] == ranked[0] and v["verdict"] == "supported" for c, v in zip(claims, verdicts))
    return {"claims": verdicts, "confidence": top / (top + second) if top else 0, "victim_of": None,
            "sufficient": supported, "judge_tokens": tokens, "judge_requests": requests}
