"""Unit tests for the cost analyzer's anomaly detection."""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from handler import detect_anomalies, top_n_by_spend


def test_detect_anomaly_clear_spike():
    by_service = {
        "EC2": {
            "2026-04-01": 100, "2026-04-02": 105, "2026-04-03": 98,
            "2026-04-04": 102, "2026-04-05": 95, "2026-04-06": 100,
            "2026-04-07": 350,  # 3.5x spike
        }
    }
    anomalies = detect_anomalies(by_service, threshold=2.0)
    assert len(anomalies) == 1
    assert anomalies[0]["service"] == "EC2"
    assert anomalies[0]["direction"] == "spike"


def test_no_anomaly_in_steady_state():
    by_service = {
        "S3": {
            f"2026-04-{i:02d}": 50 + i for i in range(1, 11)
        }
    }
    anomalies = detect_anomalies(by_service, threshold=2.5)
    assert anomalies == []


def test_skips_tiny_services():
    """Services with mean cost < $1/day are noise — skip them."""
    by_service = {
        "TinyService": {
            f"2026-04-{i:02d}": 0.05 for i in range(1, 11)
        }
    }
    by_service["TinyService"]["2026-04-10"] = 0.50  # 10x but still tiny
    anomalies = detect_anomalies(by_service, threshold=2.0)
    assert anomalies == []


def test_top_n_returns_sorted_descending():
    by_service = {
        "S3":  {"2026-04-23": 10, "2026-04-22": 12},
        "EC2": {"2026-04-23": 100, "2026-04-22": 90},
        "RDS": {"2026-04-23": 50, "2026-04-22": 55},
    }
    top = top_n_by_spend(by_service, n=2)
    assert len(top) == 2
    assert top[0]["service"] == "EC2"
    assert top[1]["service"] == "RDS"
