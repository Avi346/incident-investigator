import json
import re

from investigator.store.evidence import make_id, resolve_metric

JAVA_PREFIX = re.compile(r"^(<\*> )+(INFO|WARN|ERROR|DEBUG) +(<\*> )?--- (<\*> )?")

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


def edge_stats(con, case_id, service=None, direction="both", signal="latency", start=0, end=MAX_MINUTE, k=10):
    error = check_window(start, end)
    if error:
        return {"error": error}
    if direction not in ("in", "out", "both"):
        return {"error": "direction must be 'in', 'out' or 'both'"}
    if signal not in ("latency", "error"):
        return {"error": "signal must be 'latency' or 'error'"}

    z = "p95_z" if signal == "latency" else "error_rate_z"
    rows = con.execute(f"""
        SELECT caller, callee,
               arg_max({z}, abs({z})) FILTER (WHERE minute BETWEEN $start AND $end) AS peak_z,
               min(minute) FILTER (WHERE minute BETWEEN $start AND $end AND abs({z}) >= 3) AS onset,
               avg(p95_ms) FILTER (WHERE minute < 0) AS before_ms,
               avg(p95_ms) FILTER (WHERE minute BETWEEN $start AND $end) AS during_ms
        FROM edges
        WHERE case_id = $case
          AND ($service IS NULL
               OR ($dir IN ('in', 'both') AND callee = $service)
               OR ($dir IN ('out', 'both') AND caller = $service))
        GROUP BY caller, callee
        HAVING during_ms IS NOT NULL
        ORDER BY abs(peak_z) DESC NULLS LAST, caller, callee
        LIMIT $k
    """, {"case": case_id, "start": start, "end": end, "service": service, "dir": direction,
          "k": min(k, 15)}).fetchall()
    if not rows:
        return {"error": "no edges match these filters"}
    return {"edges": [
        {"id": make_id("edge", case_id, f"{a}>{b}", start, end), "peak_z": round(pz or 0, 1), "onset_minute": onset,
         "p95_ms_before": round(before or 0, 2), "p95_ms_during": round(during or 0, 2)}
        for a, b, pz, onset, before, during in rows
    ]}


def log_rows(con, case_id, start, end, service=None, level=None, pattern=None, k=10):
    error = check_window(start, end)
    if error:
        return {"error": error}
    if level is not None and level not in ("info", "warn", "error"):
        return {"error": "level must be 'info', 'warn' or 'error'"}
    rows = con.execute("""
        SELECT service, template_id, any_value(template), any_value(level),
               coalesce(sum(count) FILTER (WHERE minute < 0), 0) / 12 AS before,
               coalesce(sum(count) FILTER (WHERE minute BETWEEN $start AND $end), 0) / ($end - $start + 1) AS during
        FROM logs
        WHERE case_id = $case AND ($service IS NULL OR service = $service) AND ($level IS NULL OR level = $level)
          AND ($pattern IS NULL OR strpos(lower(template), lower($pattern)) > 0)
        GROUP BY service, template_id
        ORDER BY abs(ln(greatest(during, 1 / 12) / greatest(before, 1 / 12))) DESC, service, template_id
        LIMIT $k
    """, {"case": case_id, "start": start, "end": end, "service": service, "level": level,
          "pattern": pattern, "k": k}).fetchall()
    if not rows:
        return {"error": "no log templates match these filters"}
    return {"templates": [
        {"id": make_id("log", case_id, f"{svc}:{tid}", start, end), "text": JAVA_PREFIX.sub("", text)[:70], "level": lvl,
         "before": round(before, 1), "during": round(during, 1),
         "ratio": round(during / max(before, 1 / 12), 2)}
        for svc, tid, text, lvl, before, during in rows
    ]}


def top_log_templates(con, case_id, service=None, level=None, start=0, end=MAX_MINUTE, k=10):
    return log_rows(con, case_id, start, end, service=service, level=level, k=min(k, 15))


def search_logs(con, case_id, pattern, service=None, start=0, end=MAX_MINUTE, k=10):
    if not pattern.strip():
        return {"error": "pattern must not be empty"}
    return log_rows(con, case_id, start, end, service=service, pattern=pattern, k=min(k, 10))


def log_examples(con, case_id, template_id, service=None, n=3):
    rows = con.execute("""
        SELECT service, minute, message FROM log_examples
        WHERE case_id = $case AND template_id = $template AND ($service IS NULL OR service = $service)
        ORDER BY service, minute LIMIT $n
    """, {"case": case_id, "template": template_id, "service": service, "n": min(n, 3)}).fetchall()
    if not rows:
        return {"error": f"no examples for template {template_id!r}; template ids look like 't12'"}
    return {"examples": [{"service": svc, "minute": minute, "line": line[:300]} for svc, minute, line in rows]}


def tokens(output):
    return len(json.dumps(output)) // 4


if __name__ == "__main__":
    import duckdb
    con = duckdb.connect("data/evidence.duckdb", read_only=True)
    for case_id in ["c93810", "c83000"]:
        services = list_services(con, case_id)
        graph = dependency_graph(con, case_id)
        print(case_id, len(services["services"]), "services,", tokens(services), "tokens |", len(graph["calls"]), "edges,", tokens(graph), "tokens")
    print("top 15 templates in Train Ticket:", tokens(top_log_templates(con, "c83000", k=15)), "tokens")
    for row in top_log_templates(con, "c93810", k=3)["templates"]:
        print(row)
    print(search_logs(con, "c93810", "failed", k=3))
    print(log_examples(con, "c93810", "t21", n=2))
    print(log_examples(con, "c93810", "t9999"))
