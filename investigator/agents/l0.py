import json

from investigator.agents.common import MAX_TOKENS, MODEL, TASK, parse
from investigator.llm.client import call_nvidia
from investigator.tools import tools


def summary(con, case_id):
    return {
        "services": tools.list_services(con, case_id),
        "metrics": tools.top_anomalous_metrics(con, case_id, k=15),
        "edges": tools.edge_stats(con, case_id, k=10),
        "logs": tools.top_log_templates(con, case_id, k=15),
    }


def run(con, case_id, model=MODEL):
    data = json.dumps(summary(con, case_id))
    messages = [{"role": "system", "content": TASK}, {"role": "user", "content": f"Incident data:\n{data}"}]
    response = call_nvidia(model, messages, max_tokens=MAX_TOKENS)
    text = response["choices"][0]["message"]["content"] or ""
    diagnosis, error = parse(text)
    return {"case_id": case_id, "diagnosis": diagnosis.model_dump() if diagnosis else None,
            "error": error, "llm_calls": 1, "tool_calls": 0,
            "tokens": response.get("usage", {}).get("total_tokens", 0)}
