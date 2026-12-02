import os

import duckdb
import pytest

from investigator.store.evidence import resolve
from investigator.tools.tools import (
    dependency_graph, edge_stats, list_services, log_examples, metric_summary,
    search_logs, tokens, top_anomalous_metrics, top_log_templates,
)

DB = "data/evidence.duckdb"
pytestmark = pytest.mark.skipif(not os.path.exists(DB), reason="evidence store not built")

OB, TT = "c93810", "c83000"


@pytest.fixture(scope="module")
def con():
    return duckdb.connect(DB, read_only=True)


def all_calls(case_id):
    return [
        lambda con: list_services(con, case_id),
        lambda con: dependency_graph(con, case_id),
        lambda con: top_anomalous_metrics(con, case_id, k=15),
        lambda con: edge_stats(con, case_id, k=15),
        lambda con: top_log_templates(con, case_id, k=15),
        lambda con: search_logs(con, case_id, "service"),
    ]


@pytest.mark.parametrize("case_id", [OB, TT])
def test_same_answer_twice(con, case_id):
    for call in all_calls(case_id):
        assert call(con) == call(con)


@pytest.mark.parametrize("case_id", [OB, TT])
def test_outputs_stay_small(con, case_id):
    for call in all_calls(case_id):
        assert tokens(call(con)) < 700


def test_bad_inputs_give_errors(con):
    assert "error" in top_anomalous_metrics(con, OB, start=5, end=0)
    assert "error" in top_anomalous_metrics(con, OB, start=-20, end=0)
    assert "error" in top_anomalous_metrics(con, OB, kind="network")
    assert "error" in metric_summary(con, OB, "no_such_metric")
    assert "error" in edge_stats(con, OB, direction="sideways")
    assert "error" in edge_stats(con, OB, signal="speed")
    assert "error" in top_log_templates(con, OB, level="loud")
    assert "error" in search_logs(con, OB, "  ")
    assert "error" in log_examples(con, OB, "t99999")
    assert "error" in dependency_graph(con, OB, service="no-such-service")


def test_returned_ids_resolve(con):
    ids = [row["id"] for row in top_anomalous_metrics(con, OB, k=15)["metrics"]]
    ids += [row["id"] for row in edge_stats(con, OB, k=15)["edges"]]
    ids += [row["id"] for row in top_log_templates(con, OB, k=15)["templates"]]
    ids.append(metric_summary(con, OB, "checkoutservice_cpu")["id"])
    for evidence_id in ids:
        assert resolve(con, evidence_id) is not None, evidence_id


def test_made_up_ids_do_not_resolve(con):
    assert resolve(con, f"met:{OB}:checkoutservice_gpu:0-5") is None
    assert resolve(con, f"edge:{OB}:emailservice>frontend:0-5") is None
    assert resolve(con, f"log:{OB}:checkoutservice:t99999:0-5") is None
    assert resolve(con, "garbage") is None


def test_windows_before_the_alert_resolve(con):
    rows = top_anomalous_metrics(con, OB, start=-12, end=11, k=3)["metrics"]
    for row in rows:
        assert resolve(con, row["id"]) is not None, row["id"]
    assert resolve(con, f"met:{OB}:checkoutservice_cpu:-5--1") is not None
    assert resolve(con, f"met:{OB}:checkoutservice_cpu:x-y") is None
