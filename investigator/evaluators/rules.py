import math
import re

from investigator.store.evidence import parse_id, resolve

SIGNAL = {"met": "metric", "log": "log", "edge": "trace"}
DOWN_WORDS = re.compile(r"\b(drop|decreas|fell|fall|lower|less|quiet|stop|disappear|vanish|reduc)", re.IGNORECASE)
ID_PATTERN = re.compile(r"(?:met|log|edge):c\d+:[^\"\s]+")


def facts(con, evidence_id):
    found = resolve(con, evidence_id)
    if found is None:
        return None
    kind, _, key, t0, t1 = parse_id(evidence_id)
    item = {"kind": kind, "signal": SIGNAL[kind], "t0": t0, "t1": t1, "onset": found.get("onset_minute")}
    if kind == "met":
        item["services"] = {found["service"]}
        item["change"] = found["peak_z"] or 0
        item["strength"] = min(abs(item["change"]), 10)
    elif kind == "edge":
        item["services"] = {found["caller"], found["callee"]}
        latency, errors = found["peak_p95_z"] or 0, found["peak_error_z"] or 0
        item["change"] = latency if abs(latency) >= abs(errors) else errors
        item["strength"] = min(abs(item["change"]), 10)
    else:
        item["services"] = {key[0]}
        item["change"] = math.log2(found["ratio"]) if found["ratio"] > 0 else -10
        item["strength"] = min(3 * abs(item["change"]), 10)
    return item


def check_item(con, evidence_id, service, seen_ids, says_down):
    item = facts(con, evidence_id)
    if evidence_id not in seen_ids or item is None:
        return "C1_not_found", item
    if service not in item["services"]:
        return "C2_wrong_service", item
    big_enough = 1 if item["kind"] == "log" else 3
    if abs(item["change"]) < big_enough or (item["change"] < 0) != says_down:
        return "C3_no_real_change", item
    if item["t1"] < 0 or (item["onset"] is not None and item["onset"] < 0):
        return "C4_wrong_time", item
    return "ok", item


def call_pairs(con, case_id):
    rows = con.execute("SELECT DISTINCT caller, callee FROM edges WHERE case_id = $1", [case_id]).fetchall()
    return {(a, b) for a, b in rows}


def mentioned(service, text):
    return re.search(rf"(?<![\w-]){re.escape(service)}(?![\w-])", text) is not None


def check_path(claim, pairs):
    traced = {s for pair in pairs for s in pair}
    for other in traced - {claim["service"]}:
        if mentioned(other, claim["statement"]) and claim["service"] in traced:
            if (claim["service"], other) not in pairs and (other, claim["service"]) not in pairs:
                return "C5_no_path"
    return "ok"


def check_claim(con, claim, seen, pairs):
    if not claim["evidence_ids"]:
        return {"verdict": "unsupported", "reason": "no_evidence", "failures": [(None, "no_evidence")], "score": 0, "items": []}
    says_down = DOWN_WORDS.search(claim["statement"]) is not None
    results = [check_item(con, e, claim["service"], seen, says_down) for e in claim["evidence_ids"]]
    failures = [(e, r) for e, (r, _) in zip(claim["evidence_ids"], results) if r != "ok"]
    if check_path(claim, pairs) != "ok":
        failures.append((None, "C5_no_path"))
    valid = [item for r, item in results if r == "ok"]
    verdict = "supported" if not failures else "partly" if valid else "unsupported"
    return {"verdict": verdict, "reason": failures[0][1] if failures else "ok", "failures": failures,
            "score": max((i["strength"] for i in valid), default=0), "items": valid}


def first_anomalies(con, case_id):
    rows = con.execute("""
        SELECT service, min(minute) FILTER (WHERE abs(z) >= 3), max(least(abs(z), 10))
        FROM metrics WHERE case_id = $1 AND minute BETWEEN 0 AND 11 GROUP BY service
    """, [case_id]).fetchall()
    return {service: (onset, peak) for service, onset, peak in rows if onset is not None}


def victim_of(anomalies, top, pairs):
    top_onset, top_peak = anomalies.get(top, (12, 0))
    for caller, callee in sorted(pairs):
        if caller == top and callee in anomalies:
            onset, peak = anomalies[callee]
            if onset <= top_onset - 1 and peak > top_peak:
                return callee
    return None


def support(claims, verdicts, service):
    best = {}
    for claim, verdict in zip(claims, verdicts):
        if claim["service"] == service:
            for item in verdict["items"]:
                best[item["signal"]] = max(best.get(item["signal"], 0), item["strength"])
    return best


def evaluate(con, case_id, diagnosis, messages):
    seen, pairs = seen_ids(messages), call_pairs(con, case_id)
    verdicts = [check_claim(con, c, seen, pairs) for c in diagnosis["claims"]]
    return decide(con, case_id, diagnosis, verdicts, pairs)


def decide(con, case_id, diagnosis, verdicts, pairs):
    claims = diagnosis["claims"]
    ranked = diagnosis["ranked_services"]
    top = support(claims, verdicts, ranked[0])
    second = support(claims, verdicts, ranked[1]) if len(ranked) > 1 else {}
    total_top, total_second = sum(top.values()), sum(second.values())
    victim = victim_of(first_anomalies(con, case_id), ranked[0], pairs)
    enough = len(top) >= 2 or any(s >= 6 for s in top.values())
    return {
        "claims": verdicts,
        "confidence": total_top / (total_top + total_second) if total_top else 0,
        "victim_of": victim,
        "sufficient": enough and victim is None,
    }


def seen_ids(messages):
    return {i for m in messages if m["role"] == "tool" for i in ID_PATTERN.findall(m["content"])}
