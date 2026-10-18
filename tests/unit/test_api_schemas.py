"""Unit tests for AMDA API Schemas and Contracts."""

import unittest
import sys
from pathlib import Path

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.api.schemas import (
    ProjectCreateRequest,
    ProjectResponse,
    DatasetCreateRequest,
    DatasetResponse,
    MonitoringEvaluationResponse,
    DriftResultItem,
    AdaptationDecisionResponse,
    ResearchRunRecordResponse,
)


class TestAPISchemas(unittest.TestCase):
    def test_project_create_schema(self):
        req = ProjectCreateRequest(name="Test Project", description="Test Desc")
        d = req.to_dict()
        self.assertEqual(d["name"], "Test Project")
        self.assertEqual(d["description"], "Test Desc")

    def test_drift_evaluation_response_schema(self):
        item = DriftResultItem(
            feature_name="nswprice",
            metric_name="ks",
            metric_value=0.12,
            threshold_value=0.05,
            p_value=0.001,
            is_drift_detected=True,
        )
        resp = MonitoringEvaluationResponse(
            monitoring_window_id="win-123",
            reference_window_id="win-000",
            aggregate_severity=0.14,
            severity_category="high",
            is_drift_detected=True,
            feature_drift_results=[item],
            labels_available=False,
            timestamp="2026-10-18T12:00:00Z",
        )
        d = resp.to_dict()
        self.assertEqual(d["aggregate_severity"], 0.14)
        self.assertEqual(d["severity_category"], "high")
        self.assertTrue(d["is_drift_detected"])
        self.assertEqual(len(d["feature_drift_results"]), 1)
        self.assertEqual(d["feature_drift_results"][0]["feature_name"], "nswprice")

    def test_adaptation_decision_response_schema(self):
        resp = AdaptationDecisionResponse(
            id="dec-123",
            project_id="proj-123",
            model_version_id="mod-123",
            monitoring_window_id="win-123",
            policy_version_id="pol-123",
            selected_action="RETRAIN",
            policy_variant="A0",
            evidence_snapshot={"severity": 0.14, "labels_available": False},
            decision_status="pending",
            decision_reason="High severity drift exceeds theta_2",
            created_at="2026-10-18T12:00:00Z",
        )
        d = resp.to_dict()
        self.assertEqual(d["selected_action"], "RETRAIN")
        self.assertEqual(d["policy_variant"], "A0")


if __name__ == "__main__":
    unittest.main()
