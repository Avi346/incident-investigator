import json

from investigator.store.evidence import make_id, resolve_metric

MIN_MINUTE, MAX_MINUTE = -12, 11
METRIC_KINDS = ["cpu", "mem", "disk", "socket", "latency", "error", "other"]


def rounded(summary):
    return {k: round(v, 2) if isinstance(v, float) else v for k, v in summary.items()}


def check_window(start, end):
    if not (MIN_MINUTE <= start <= end <= MAX_MINUTE):
        return f"window must satisfy {MIN_MINUTE} <= start <= end <= {MAX_MINUTE}, got {start} to {end}"
    return None


def services_with(con, case_id, table):
    if table == "edges":
        sql = "SELECT caller FROM edges WHERE case_id = $1 UNION SELECT callee FROM edges WHERE case_id = $1"
    else:
        sql = f"SELECT DISTINCT service FROM {table} WHERE case_id = $1"
    return {row[0] for row in con.execute(sql, [case_id]).fetchall()}


def list_services(con, case_id):
    signals = {"metrics": "m", "logs": "l", "edges": "t"}
    found = {table: services_with(con, case_id, table) for table in signals}
    every = sorted(set().union(*found.values()))
    services = {s: "".join(letter for table, letter in signals.items() if s in found[table]) for s in every}
    return {"legend": "m=metrics l=logs t=traces", "services": services}


def dependency_graph(con, case_id, start=MIN_MINUTE, end=MAX_MINUTE, service=None):
    error = check_window(start, end)
    if error:
        return {"error": error}
    rows = con.execute("""
        SELECT caller, callee, sum(calls) AS calls FROM edges
        WHERE case_id = $case AND minute BETWEEN $start AND $end
          AND ($service IS NULL OR caller = $service OR callee = $service)
        GROUP BY caller, callee ORDER BY calls DESC, caller, callee LIMIT 80
    """, {"case": case_id, "start": start, "end": end, "service": service}).fetchall()
    if not rows:
        return {"error": f"no calls found for service {service!r}" if service else "no calls found"}
    return {"window": f"{start} to {end}", "calls": {f"{a}>{b}": int(n) for a, b, n in rows}}


def top_anomalous_metrics(con, case_id, start=0, end=MAX_MINUTE, service=None, kind=None, k=10):
    error = check_window(start, end)
    if error:
        return {"error": error}
    if kind is not None and kind not in METRIC_KINDS:
        return {"error": f"kind must be one of {METRIC_KINDS}"}
    rows = con.execute("""
        SELECT metric, any_value(service), arg_max(z, abs(z)) AS peak_z,
               min(minute) FILTER (WHERE abs(z) >= 3) AS onset
        FROM metrics
        WHERE case_id = $case AND minute BETWEEN $start AND $end
          AND ($service IS NULL OR service = $service) AND ($kind IS NULL OR kind = $kind)
        GROUP BY metric ORDER BY abs(peak_z) DESC, metric LIMIT $k
    """, {"case": case_id, "start": start, "end": end, "service": service, "kind": kind,
          "k": min(k, 15)}).fetchall()
    if not rows:
        return {"error": "no metrics match these filters"}
    return {"metrics": [
        {"id": make_id("met", case_id, metric, start, end), "service": svc,
         "peak_z": round(peak_z, 1), "onset_minute": onset}
        for metric, svc, peak_z, onset in rows
    ]}


def metric_summary(con, case_id, metric, start=0, end=MAX_MINUTE):
    error = check_window(start, end)
    if error:
        return {"error": error}
    summary = resolve_metric(con, case_id, metric, start, end)
    if summary is None:
        return {"error": f"unknown metric {metric!r}; use top_anomalous_metrics to find metric names"}
    return {"id": make_id("met", case_id, metric, start, end), **rounded(summary)}


def tokens(output):
    return len(json.dumps(output)) // 4


if __name__ == "__main__":
    import duckdb
    con = duckdb.connect("data/evidence.duckdb", read_only=True)
    for case_id in ["c93810", "c83000"]:
        services = list_services(con, case_id)
        graph = dependency_graph(con, case_id)
        print(case_id, len(services["services"]), "services,", tokens(services), "tokens |", len(graph["calls"]), "edges,", tokens(graph), "tokens")
    top = top_anomalous_metrics(con, "c83000", k=15)
    print("top 15 metrics in Train Ticket:", tokens(top), "tokens")
    for row in top_anomalous_metrics(con, "c93810", 0, 5, k=5)["metrics"]:
        print(row)
    print(top_anomalous_metrics(con, "c93810", kind="latency", k=3))
    print(metric_summary(con, "c93810", "checkoutservice_cpu", 0, 5))
    print(metric_summary(con, "c93810", "checkout_cpu"))
    print(top_anomalous_metrics(con, "c93810", kind="network"))
