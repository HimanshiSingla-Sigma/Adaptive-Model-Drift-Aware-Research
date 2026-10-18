"""Integration tests for AMDA FastAPI endpoints and persistence."""

import unittest
import sys
from pathlib import Path
from fastapi.testclient import TestClient

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.api.app import app


class TestAPIEndpoints(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_root_endpoint(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("AMDA", data["name"])
        self.assertEqual(data["docs"], "/docs")

    def test_health_endpoint(self):
        res = self.client.get("/api/v1/health")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "healthy")
        self.assertIn("persistence", data)
        self.assertIn("mode", data["persistence"])

    def test_info_endpoint(self):
        res = self.client.get("/api/v1/info")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["protocol"]["name"], "AMDA_Standard_Research_Protocol")
        self.assertEqual(data["protocol"]["seeds"], [42, 123, 456, 789, 1024])

    def test_projects_crud(self):
        create_res = self.client.post("/api/v1/projects", json={
            "name": "Integration Test Project",
            "description": "Test description",
        })
        self.assertEqual(create_res.status_code, 201)
        project = create_res.json()
        self.assertEqual(project["name"], "Integration Test Project")
        project_id = project["id"]

        get_res = self.client.get(f"/api/v1/projects/{project_id}")
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["id"], project_id)

    def test_champion_model_endpoint(self):
        res = self.client.get("/api/v1/models/champion")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["model_name"], "ELEC2_Champion_Classifier")
        self.assertIn("metrics", data)
        self.assertAlmostEqual(data["metrics"]["metrics"]["macro_f1"], 0.8069, places=3)

    def test_monitoring_drift_endpoint(self):
        ref = [[0.1, 0.2], [0.2, 0.3], [0.3, 0.4], [0.4, 0.5]]
        cur = [[0.8, 0.9], [0.7, 0.8], [0.9, 1.0], [0.6, 0.7]]

        res = self.client.post("/api/v1/monitoring/drift", json={
            "reference_data": ref,
            "current_data": cur,
            "feature_names": ["f1", "f2"],
        })
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("aggregate_severity", data)
        self.assertIn("severity_category", data)
        self.assertIn("top_drifting_features", data)

    def test_monitoring_degradation_endpoint(self):
        res = self.client.post("/api/v1/monitoring/degradation", json={
            "baseline_metrics": {"macro_f1": 0.80},
            "current_metrics": {"macro_f1": 0.70},
            "higher_is_better": True,
        })
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertAlmostEqual(data["degradation"]["macro_f1"], 0.1250, places=3)

    def test_policy_evaluate_endpoint(self):
        res = self.client.post("/api/v1/policy/evaluate", json={
            "policy_variant": "A0",
            "data_quality_valid": True,
            "sample_count": 100,
            "drift_severity": 0.15,
            "labels_available": True,
            "performance_degradation": 0.12,
            "model_type": "RandomForestClassifier",
            "supports_incremental_update": False,
        })
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["selected_action"], "RETRAIN")
        self.assertIn("retraining", data["decision_reason"].lower())

    def test_research_exports_endpoint(self):
        # Markdown export
        md_res = self.client.get("/api/v1/research/export?format=markdown")
        self.assertEqual(md_res.status_code, 200)
        self.assertIn("| dataset", md_res.text)
        self.assertIn("A0_AMDA_FULL", md_res.text)

        # LaTeX export
        latex_res = self.client.get("/api/v1/research/export?format=latex")
        self.assertEqual(latex_res.status_code, 200)
        self.assertIn("\\begin{tabular}", latex_res.text)

        # CSV export
        csv_res = self.client.get("/api/v1/research/export?format=csv")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("mean_macro_f1", csv_res.text)

    def test_orchestration_run_endpoint(self):
        res = self.client.post("/api/v1/orchestration/run", json={
            "project_id": "test_proj",
            "policy_variant": "A0",
            "window_start": 2000,
            "window_size": 200,
            "delayed_labels": False,
        })
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["completed"])
        self.assertIn("selected_action", data)
        self.assertIn("audit_trace", data)


if __name__ == "__main__":
    unittest.main()
