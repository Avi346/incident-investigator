import numpy as np

from scoring.stats import cochran_q, holm, mcnemar


def test_mcnemar_counts_disagreements():
    a = np.array([1, 1, 1, 1, 1, 0, 0, 0, 1, 1], bool)
    b = np.array([0, 0, 0, 0, 1, 0, 0, 0, 1, 1], bool)
    result = mcnemar(a, b)
    assert (result["only_first"], result["only_second"]) == (4, 0)
    assert abs(result["p"] - 0.125) < 1e-9


def test_cochran_q_hand_example():
    result = cochran_q(np.array([1, 1, 0, 1]), np.array([1, 0, 0, 1]), np.array([0, 0, 0, 1]))
    assert abs(result["q"] - 3.0) < 1e-9


def test_holm_keeps_order():
    assert holm({"a": 0.01, "b": 0.04, "c": 0.03}) == {"a": 0.03, "c": 0.06, "b": 0.06}
