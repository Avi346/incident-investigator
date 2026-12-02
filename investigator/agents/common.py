import json

from pydantic import ValidationError

from investigator.agents.schema import Diagnosis

MODEL = "minimaxai/minimax-m3.1-flash"
MAX_TOKENS = 16000

TASK = """You are investigating an incident in a microservice system. An alert fired at minute 0.
One service has a fault (cpu, mem, disk, socket, delay or loss). Find it.

Answer with only a JSON object:
{"ranked_services": [up to 5 services, most likely first],
 "fault_type": "cpu" | "mem" | "disk" | "socket" | "delay" | "loss" | "unknown",
 "confidence": number from 0 to 1,
 "abstain": true if the evidence is too weak to name a service,
 "claims": [{"service": "...", "statement": "what the evidence shows", "evidence_ids": ["ids copied exactly from the data"]}]}
The first service must have at least one claim with an evidence id. Never invent evidence ids.
Each claim must state an anomaly that supports suspecting that service; do not add claims that only rule services out."""


def parse(text):
    try:
        start, end = text.index("{"), text.rindex("}") + 1
        return Diagnosis.model_validate(json.loads(text[start:end])), None
    except (ValueError, ValidationError) as e:
        return None, str(e)[:500]
