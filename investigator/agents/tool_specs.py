import json

from investigator.tools import tools


def spec(name, description, **params):
    required = [p for p, (_, _, need) in params.items() if need]
    properties = {p: {"type": t, "description": d} for p, (t, d, _) in params.items()}
    return {"type": "function", "function": {
        "name": name,
        "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required},
    }}


WINDOW = {
    "start": ("integer", "first minute, relative to the alert (-12 to 11)", False),
    "end": ("integer", "last minute, relative to the alert (-12 to 11)", False),
}
SERVICE = {"service": ("string", "only this service", False)}

SPECS = [
    spec("list_services", "List services and which signals (metrics, logs, traces) each has."),
    spec("dependency_graph", "Who calls whom, with call counts.", **SERVICE, **WINDOW),
    spec("top_anomalous_metrics", "Metrics that changed most after the alert, with evidence ids.",
         **SERVICE, **WINDOW,
         kind=("string", "cpu, mem, disk, socket, latency, error or other", False),
         k=("integer", "how many rows, at most 15", False)),
    spec("metric_summary", "Before/during numbers for one metric, with its evidence id.",
         metric=("string", "metric name, e.g. cartservice_cpu", True), **WINDOW),
    spec("edge_stats", "Calls between services whose latency changed most, with evidence ids.",
         **SERVICE, **WINDOW,
         direction=("string", "in, out or both", False),
         signal=("string", "latency or error", False),
         k=("integer", "how many rows", False)),
    spec("top_log_templates", "Log patterns whose rate changed most, with evidence ids.",
         **SERVICE, **WINDOW,
         level=("string", "error, warn or info", False),
         k=("integer", "how many rows, at most 15", False)),
    spec("search_logs", "Log patterns containing some text, with evidence ids.",
         pattern=("string", "text to look for", True), **SERVICE, **WINDOW,
         k=("integer", "how many rows, at most 10", False)),
    spec("log_examples", "A few raw log lines for one log pattern.",
         template_id=("string", "template id like t12", True), **SERVICE,
         n=("integer", "how many lines", False)),
]


NAMES = [s["function"]["name"] for s in SPECS]


def run_tool(con, case_id, name, arguments):
    if name not in NAMES:
        return {"error": f"unknown tool {name!r}; tools are {NAMES}"}
    try:
        args = {k: v for k, v in json.loads(arguments or "{}").items() if v not in ("", None)}
        return getattr(tools, name)(con, case_id, **args)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
