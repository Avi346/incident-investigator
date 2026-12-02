import re


def make_id(kind, case_id, key, t0, t1):
    return f"{kind}:{case_id}:{key}:{t0}-{t1}"


def parse_id(evidence_id):
    kind, case_id, *key, window = evidence_id.split(":")
    t0, t1 = re.fullmatch(r"(-?\d+)-(-?\d+)", window).groups()
    return kind, case_id, key, int(t0), int(t1)


def resolve_metric(con, case_id, metric, t0, t1):
    row = con.execute("""
        SELECT any_value(service), any_value(kind),
               avg(value) FILTER (WHERE minute < 0),
               avg(value) FILTER (WHERE minute BETWEEN $t0 AND $t1),
               arg_max(z, abs(z)) FILTER (WHERE minute BETWEEN $t0 AND $t1),
               min(minute) FILTER (WHERE minute BETWEEN $t0 AND $t1 AND abs(z) >= 3)
        FROM metrics WHERE case_id = $case AND metric = $metric
    """, {"case": case_id, "metric": metric, "t0": t0, "t1": t1}).fetchone()
    if row[0] is None:
        return None
    service, kind, baseline, incident, peak_z, onset = row
    return {"service": service, "kind": kind, "baseline_mean": baseline,
            "incident_mean": incident, "peak_z": peak_z, "onset_minute": onset}


def resolve_log(con, case_id, service, template_id, t0, t1):
    row = con.execute("""
        SELECT any_value(template), any_value(level),
               coalesce(sum(count) FILTER (WHERE minute < 0), 0) / 12,
               coalesce(sum(count) FILTER (WHERE minute BETWEEN $t0 AND $t1), 0) / ($t1 - $t0 + 1)
        FROM logs WHERE case_id = $case AND service = $service AND template_id = $template
    """, {"case": case_id, "service": service, "template": template_id, "t0": t0, "t1": t1}).fetchone()
    if row[0] is None:
        return None
    template, level, baseline, incident = row
    # a template never seen before counts as if it appeared once
    ratio = incident / max(baseline, 1 / 12)
    return {"service": service, "template": template, "level": level,
            "baseline_per_min": baseline, "incident_per_min": incident, "ratio": ratio}


def resolve_edge(con, case_id, caller, callee, t0, t1):
    row = con.execute("""
        SELECT count(*),
               avg(p95_ms) FILTER (WHERE minute < 0),
               avg(p95_ms) FILTER (WHERE minute BETWEEN $t0 AND $t1),
               arg_max(p95_z, abs(p95_z)) FILTER (WHERE minute BETWEEN $t0 AND $t1),
               max(error_rate_z) FILTER (WHERE minute BETWEEN $t0 AND $t1),
               min(minute) FILTER (WHERE minute BETWEEN $t0 AND $t1 AND abs(p95_z) >= 3)
        FROM edges WHERE case_id = $case AND caller = $caller AND callee = $callee
    """, {"case": case_id, "caller": caller, "callee": callee, "t0": t0, "t1": t1}).fetchone()
    if row[0] == 0:
        return None
    _, baseline, incident, peak_z, error_z, onset = row
    return {"caller": caller, "callee": callee, "baseline_p95_ms": baseline,
            "incident_p95_ms": incident, "peak_p95_z": peak_z, "peak_error_z": error_z, "onset_minute": onset}


def resolve(con, evidence_id):
    try:
        kind, case_id, key, t0, t1 = parse_id(evidence_id)
        if kind == "met":
            return resolve_metric(con, case_id, key[0], t0, t1)
        if kind == "log":
            return resolve_log(con, case_id, key[0], key[1], t0, t1)
        if kind == "edge":
            caller, callee = key[0].split(">")
            return resolve_edge(con, case_id, caller, callee, t0, t1)
    except (ValueError, IndexError, AttributeError):
        pass
    return None


if __name__ == "__main__":
    import duckdb
    con = duckdb.connect("data/evidence.duckdb", read_only=True)
    for eid in ["met:c93810:checkoutservice_cpu:0-5",
                "log:c93810:checkoutservice:t21:0-5",
                "edge:c93810:checkoutservice>emailservice:0-5",
                "edge:c93810:emailservice>frontend:0-5",
                "nonsense"]:
        print(eid, "->", resolve(con, eid))
