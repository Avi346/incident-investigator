import json

from investigator.agents import s1, s2
from investigator.agents.common import MODEL
from investigator.agents.tool_specs import SPECS
from investigator.evaluators.rules import evaluate as rule_evaluate

SPECIALIST_LLM_CALLS = 4
SPECIALIST_TOOL_CALLS = 6
COORDINATOR_CALLS = 3

TEAMS = {
    "telemetry": ["list_services", "dependency_graph", "top_anomalous_metrics", "metric_summary", "edge_stats"],
    "logs": ["list_services", "top_log_templates", "search_logs", "log_examples"],
}
MERGE = ("Specialists investigated this incident with different tools. Merge their findings into one JSON answer. "
         "Only cite evidence ids that appear in their reports.\n")


def no_review(con, case_id, diagnosis, messages):
    return None


def specialist(con, case_id, model, team, question=""):
    specs = [s for s in SPECS if s["function"]["name"] in TEAMS[team]]
    start = (f"You are the {team} specialist. Investigate with your tools only; you have at most "
             f"{SPECIALIST_TOOL_CALLS} tool calls. {question}When you are sure, give the JSON answer.")
    return s1.run(con, case_id, model, review=no_review, specs=specs, start=start,
                  max_llm=SPECIALIST_LLM_CALLS, max_tools=SPECIALIST_TOOL_CALLS)


def coordinate(con, case_id, model, evaluate, reports):
    text = MERGE + "\n".join(f"{team} report: {json.dumps(out['diagnosis'])}" for team, out in reports.items())
    context = [m for out in reports.values() for m in out["messages"]]
    out = s2.run(con, case_id, model, evaluate, context=context, specs=None, start=text, max_llm=COORDINATOR_CALLS)
    for part in reports.values():
        for key in ["llm_calls", "tool_calls", "tokens"]:
            out[key] += part[key]
    out["specialists"] = {team: part["messages"] for team, part in reports.items()}
    return out


def run(con, case_id, model=MODEL, evaluate=rule_evaluate):
    reports = {team: specialist(con, case_id, model, team) for team in TEAMS}
    return coordinate(con, case_id, model, evaluate, reports)
