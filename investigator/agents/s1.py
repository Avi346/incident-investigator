import json

from investigator.agents.common import MAX_TOKENS, MODEL, TASK, parse
from investigator.agents.tool_specs import SPECS, run_tool
from investigator.llm.client import call_nvidia

MAX_LLM_CALLS = 10
MAX_TOOL_CALLS = 12
RECHECKS = 2

START = f"Investigate this incident with the tools. You have at most {MAX_TOOL_CALLS} tool calls in total, so choose them well. When you are sure, give the JSON answer."
RECHECK = "Re-check your evidence: is each claim supported by the ids you cited? Then give the full JSON answer again."
FINAL = "No more tool calls are allowed. Give the JSON answer now."


def recheck(con, case_id, diagnosis, messages):
    return RECHECK


def run(con, case_id, model=MODEL, review=recheck, specs=SPECS, start=START,
        max_llm=MAX_LLM_CALLS, max_tools=MAX_TOOL_CALLS):
    messages = [{"role": "system", "content": TASK}, {"role": "user", "content": start}]
    llm_calls = tool_calls = rechecks = tokens = 0
    diagnosis, error = None, "no answer"

    while llm_calls < max_llm:
        last_call = llm_calls == max_llm - 1
        no_tools = last_call or tool_calls >= max_tools or not specs
        if no_tools and messages[-1]["role"] == "tool":
            messages.append({"role": "user", "content": FINAL})
        response = call_nvidia(model, messages, tools=None if no_tools else specs, max_tokens=MAX_TOKENS)
        llm_calls += 1
        tokens += response.get("usage", {}).get("total_tokens", 0)
        message = response["choices"][0]["message"]
        calls = message.get("tool_calls") or []
        messages.append({"role": "assistant", "content": message.get("content") or "", **({"tool_calls": calls} if calls else {})})

        if calls:
            for call in calls:
                if tool_calls < max_tools:
                    tool_calls += 1
                    result = run_tool(con, case_id, call["function"]["name"], call["function"]["arguments"])
                else:
                    result = {"error": "tool budget used up"}
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result)})
            continue

        diagnosis, error = parse(message.get("content") or "")
        if last_call:
            break
        if error:
            messages.append({"role": "user", "content": f"Your answer was not valid: {error}\nGive the corrected JSON answer."})
        elif rechecks < RECHECKS:
            feedback = review(con, case_id, diagnosis, messages)
            if feedback is None:
                break
            rechecks += 1
            note = " No tool calls are left, so use the tool results above." if no_tools else " You may use tools."
            messages.append({"role": "user", "content": feedback + note})
        else:
            break

    return {"case_id": case_id, "diagnosis": diagnosis.model_dump() if diagnosis else None, "error": error,
            "llm_calls": llm_calls, "tool_calls": tool_calls, "tokens": tokens, "rounds": rechecks, "messages": messages}
