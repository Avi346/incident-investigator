from typing import Literal

from pydantic import BaseModel, Field, model_validator

FaultType = Literal["cpu", "mem", "disk", "socket", "delay", "loss", "unknown"]


class Claim(BaseModel):
    service: str
    statement: str
    evidence_ids: list[str] = Field(default_factory=list)


class Diagnosis(BaseModel):
    ranked_services: list[str] = Field(min_length=1, max_length=5)
    fault_type: FaultType
    confidence: float = Field(ge=0, le=1)
    abstain: bool
    claims: list[Claim]

    @model_validator(mode="after")
    def top_service_cites_evidence(self):
        top = self.ranked_services[0]
        if not any(c.service == top and c.evidence_ids for c in self.claims):
            raise ValueError(f"the top service {top!r} needs at least one claim with an evidence id")
        return self
