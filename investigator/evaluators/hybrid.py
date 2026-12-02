from investigator.evaluators import rules
from investigator.evaluators.judge import BATCH, judge_batch

BORDERLINE = 4.5


def unclear(claim, verdict, pairs):
    if verdict["verdict"] == "unsupported":
        return False
    traced = {s for pair in pairs for s in pair} - {claim["service"]}
    propagation = any(rules.mentioned(other, claim["statement"]) for other in traced)
    return propagation or verdict["score"] < BORDERLINE


def evaluate(con, case_id, diagnosis, messages):
    seen, pairs = rules.seen_ids(messages), rules.call_pairs(con, case_id)
    claims = diagnosis["claims"]
    verdicts = [rules.check_claim(con, c, seen, pairs) for c in claims]
    picked = [i for i, (c, v) in enumerate(zip(claims, verdicts)) if unclear(c, v, pairs)]

    tokens = requests = 0
    for start in range(0, len(picked), BATCH):
        batch = picked[start:start + BATCH]
        judged, used = judge_batch(con, diagnosis["fault_type"], [claims[i] for i in batch], seen)
        tokens, requests = tokens + used, requests + 1
        for i, verdict in zip(batch, judged):
            items = verdicts[i]["items"] if verdict["verdict"] != "unsupported" else []
            verdicts[i] = {**verdict, "items": items}

    result = rules.decide(con, case_id, diagnosis, verdicts, pairs)
    return {**result, "judge_tokens": tokens, "judge_requests": requests, "escalated": len(picked)}
