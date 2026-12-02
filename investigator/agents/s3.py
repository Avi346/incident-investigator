from investigator.agents import s2
from investigator.agents.common import MODEL
from investigator.evaluators import judge


def run(con, case_id, model=MODEL):
    return s2.run(con, case_id, model, evaluate=judge.evaluate)
