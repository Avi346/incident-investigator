import os

import duckdb
import pytest

from investigator.evaluators.rules import call_pairs, check_claim, check_item, victim_of

DB = "data/evidence.duckdb"
pytestmark = pytest.mark.skipif(not os.path.exists(DB), reason="evidence store not built")

CASE = "c93810"
CPU = f"met:{CASE}:checkoutservice_cpu:0-11"
REC_MEM = f"met:{CASE}:recommendationservice_mem:0-11"
EMAIL_MEM = f"met:{CASE}:emailservice_mem:0-11"
SMALL_LOG = f"log:{CASE}:checkoutservice:t21:0-11"
EARLY = f"met:{CASE}:checkoutservice_latency-90:-12-11"
BEFORE = f"met:{CASE}:checkoutservice_cpu:-12--1"
SEEN = {CPU, REC_MEM, EMAIL_MEM, SMALL_LOG, EARLY, BEFORE}


@pytest.fixture(scope="module")
def con():
    return duckdb.connect(DB, read_only=True)


def test_good_evidence_passes(con):
    assert check_item(con, CPU, "checkoutservice", SEEN, False)[0] == "ok"


def test_c1_not_returned_or_not_real(con):
    assert check_item(con, CPU, "checkoutservice", set(), False)[0] == "C1_not_found"
    fake = f"met:{CASE}:checkoutservice_gpu:0-11"
    assert check_item(con, fake, "checkoutservice", {fake}, False)[0] == "C1_not_found"


def test_c2_wrong_service(con):
    assert check_item(con, CPU, "emailservice", SEEN, False)[0] == "C2_wrong_service"


def test_c3_wrong_direction_or_too_small(con):
    assert check_item(con, REC_MEM, "recommendationservice", SEEN, False)[0] == "C3_no_real_change"
    assert check_item(con, REC_MEM, "recommendationservice", SEEN, True)[0] == "ok"
    assert check_item(con, SMALL_LOG, "checkoutservice", SEEN, False)[0] == "C3_no_real_change"


def test_c4_wrong_time(con):
    assert check_item(con, EARLY, "checkoutservice", SEEN, False)[0] == "C4_wrong_time"
    assert check_item(con, BEFORE, "checkoutservice", SEEN, False)[0] != "ok"


def test_c5_no_call_path(con):
    pairs = call_pairs(con, CASE)
    claim = {"service": "emailservice", "statement": "emailservice memory rose, slowing frontend", "evidence_ids": [EMAIL_MEM]}
    assert check_claim(con, claim, SEEN, pairs)["reason"] == "C5_no_path"
    claim["statement"] = "emailservice memory rose, slowing checkoutservice"
    assert check_claim(con, claim, SEEN, pairs)["verdict"] == "supported"


def test_claim_verdicts(con):
    pairs = call_pairs(con, CASE)
    claim = {"service": "checkoutservice", "statement": "cpu and logs rose", "evidence_ids": [CPU, SMALL_LOG]}
    assert check_claim(con, claim, SEEN, pairs)["verdict"] == "partly"
    claim["evidence_ids"] = [SMALL_LOG]
    assert check_claim(con, claim, SEEN, pairs)["verdict"] == "unsupported"
    claim["evidence_ids"] = []
    assert check_claim(con, claim, SEEN, pairs)["reason"] == "no_evidence"


def test_c6_victim():
    pairs = {("frontend", "checkoutservice")}
    assert victim_of({"frontend": (2, 5), "checkoutservice": (0, 10)}, "frontend", pairs) == "checkoutservice"
    assert victim_of({"frontend": (0, 10), "checkoutservice": (0, 10)}, "frontend", pairs) is None
    assert victim_of({"frontend": (2, 5), "checkoutservice": (0, 10)}, "checkoutservice", pairs) is None


def test_hybrid_sends_only_unclear_claims():
    from investigator.evaluators.hybrid import unclear
    pairs = {("frontend", "checkoutservice")}
    strong = {"verdict": "supported", "score": 10}
    weak = {"verdict": "supported", "score": 3.5}
    failed = {"verdict": "unsupported", "score": 0}
    plain = {"service": "checkoutservice", "statement": "cpu rose"}
    blames = {"service": "checkoutservice", "statement": "cpu rose and slowed frontend"}
    assert not unclear(plain, strong, pairs)
    assert unclear(plain, weak, pairs)
    assert unclear(blames, strong, pairs)
    assert not unclear(blames, failed, pairs)
