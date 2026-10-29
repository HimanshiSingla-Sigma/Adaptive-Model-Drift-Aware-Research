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
        from amda.api.security import create_access_token
        self.test_user_id = "test_integration_user_001"
        self.token = create_access_token(
            user_id=self.test_user_id,
            email="test_integration@example.com",
            display_name="IntegrationUser",
        )
        self.headers = {"Authorization": f"Bearer {self.token}"}
        self.client = TestClient(app, headers=self.headers)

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
        # 1. Unpopulated project / workspace returns has_champion: False
        res_empty = self.client.get("/api/v1/models/champion?project_name=Empty_Project_Unpopulated")
        self.assertEqual(res_empty.status_code, 200)
        empty_data = res_empty.json()
        self.assertFalse(empty_data["has_champion"])
        self.assertIn("message", empty_data)

        # 2. Populated project with registered champion model returns has_champion: True with model details
        from amda.persistence import repo
        proj = repo.create_project(name="Champion_Integration_Project", description="Test Project", owner_id=self.test_user_id)
        ds = repo.register_dataset(project_id=str(proj["id"]), name="Test_DS", task_type="binary_classification", target_column="target")
        model = repo.register_model(project_id=str(proj["id"]), dataset_id=str(ds["id"]), name="Champion_Test_Classifier", task_type="binary_classification")
        repo.create_model_version(
            model_id=str(model["id"]),
            version_number=1,
            model_type="RandomForestClassifier",
            storage_path="models/test_v1.joblib",
            metrics={"macro_f1": 0.8069, "accuracy": 0.85},
            is_champion=True,
        )

        res = self.client.get(f"/api/v1/models/champion?project_id={proj['id']}")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["has_champion"])
        self.assertEqual(data["model_name"], "Champion_Test_Classifier")
        self.assertEqual(data["model_type"], "RandomForestClassifier")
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
        # U5: absolute degradation 0.80 - 0.70
        self.assertAlmostEqual(data["degradation"]["macro_f1"], 0.1000, places=3)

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
        from amda.persistence import repo
        repo.insert("projects", {"id": "test_proj", "name": "Orchestration Test Project", "owner_id": self.test_user_id})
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
