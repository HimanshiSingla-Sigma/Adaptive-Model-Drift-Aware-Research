"""Unit tests for LangGraph agentic workflow execution."""

import unittest
import sys
from pathlib import Path
import numpy as np
from sklearn.ensemble import RandomForestClassifier

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.orchestration.workflow import create_amda_graph
from amda.orchestration.state import AgentState


class TestLangGraphWorkflow(unittest.TestCase):
    def setUp(self):
        np.random.seed(42)
        self.n_samples = 150
        self.n_features = 3
        self.feature_names = ["feat_0", "feat_1", "feat_2"]

        self.ref_data = np.random.normal(0, 1, size=(self.n_samples, self.n_features))
        y_ref = (self.ref_data[:, 0] > 0).astype(int)

        self.model = RandomForestClassifier(n_estimators=10, random_state=42)
        self.model.fit(self.ref_data, y_ref)

        self.graph = create_amda_graph()

    def test_workflow_stationary_data_selects_skip(self):
        """Stationary data window should pass data validation, detect low drift, and route to SKIP."""
        cur_data = np.random.normal(0, 1, size=(self.n_samples, self.n_features))
        y_cur = (cur_data[:, 0] > 0).astype(int)

        initial_state: AgentState = {
            "run_id": "test_run_stationary",
            "project_id": "p1",
            "model_name": "RF_Incumbent",
            "policy_variant": "A0",
            "reference_data": self.ref_data,
            "current_data": cur_data,
            "current_labels": y_cur,
            "feature_names": self.feature_names,
            "incumbent_model": self.model,
            "baseline_metrics": {"macro_f1": 0.85},
            "audit_trace": [],
        }

        final_state = self.graph.invoke(initial_state)

        self.assertTrue(final_state["completed"])
        self.assertTrue(final_state["data_quality_valid"])
        self.assertEqual(final_state["selected_action"], "SKIP")
        self.assertIsNotNone(final_state["explanation"])
        self.assertGreater(len(final_state["audit_trace"]), 5)

    def test_workflow_severe_drift_with_labels_executes_retrain(self):
        """Severe drift with labels triggers RETRAIN, executes candidate training and validation."""
        # Shifted current distribution
        cur_data = np.random.normal(3.0, 1.5, size=(self.n_samples, self.n_features))
        # Label regime inverted
        y_cur = (cur_data[:, 1] > 2.0).astype(int)

        initial_state: AgentState = {
            "run_id": "test_run_drift",
            "project_id": "p1",
            "model_name": "RF_Incumbent",
            "policy_variant": "A0",
            "reference_data": self.ref_data,
            "current_data": cur_data,
            "current_labels": y_cur,
            "feature_names": self.feature_names,
            "incumbent_model": self.model,
            "baseline_metrics": {"macro_f1": 0.85},
            "audit_trace": [],
        }

        final_state = self.graph.invoke(initial_state)

        self.assertTrue(final_state["completed"])
        self.assertEqual(final_state["selected_action"], "RETRAIN")
        self.assertIsNotNone(final_state["candidate_model"])
        self.assertIn("candidate_validation", final_state)
        self.assertIsNotNone(final_state["xai_evidence"])
        self.assertIsNotNone(final_state["explanation"])

    def test_workflow_severe_drift_without_labels_does_not_adapt(self):
        """Policy v1.1: without labels, drift is detected but benefit is unmeasurable, so no adaptation (SKIP)."""
        cur_data = np.random.normal(3.0, 1.5, size=(self.n_samples, self.n_features))

        initial_state: AgentState = {
            "run_id": "test_run_unsupervised",
            "project_id": "p1",
            "model_name": "RF_Incumbent",
            "policy_variant": "A0",
            "reference_data": self.ref_data,
            "current_data": cur_data,
            "current_labels": None,  # No labels available
            "feature_names": self.feature_names,
            "incumbent_model": self.model,
            "baseline_metrics": {"macro_f1": 0.85},
            "audit_trace": [],
        }

        final_state = self.graph.invoke(initial_state)

        self.assertTrue(final_state["completed"])
        self.assertFalse(final_state["labels_available"])
        self.assertEqual(final_state["selected_action"], "SKIP")
        self.assertIn("SKIP_UNSUPERVISED_DRIFT_UNVERIFIED", final_state["decision"]["reason_codes"])
        self.assertIsNone(final_state.get("candidate_model"))

    def test_workflow_invalid_data_short_circuits_to_audit(self):
        """Invalid data (e.g. NaNs) must fail data quality and short-circuit directly to audit persistence."""
        cur_data = np.random.normal(0, 1, size=(50, self.n_features))
        cur_data[10, 0] = np.nan  # Inject NaN

        initial_state: AgentState = {
            "run_id": "test_run_nan",
            "project_id": "p1",
            "model_name": "RF_Incumbent",
            "policy_variant": "A0",
            "reference_data": self.ref_data,
            "current_data": cur_data,
            "current_labels": None,
            "feature_names": self.feature_names,
            "incumbent_model": self.model,
            "baseline_metrics": {"macro_f1": 0.85},
            "audit_trace": [],
        }

        final_state = self.graph.invoke(initial_state)

        self.assertTrue(final_state["completed"])
        self.assertFalse(final_state["data_quality_valid"])
        # Should NOT have calculated drift or evaluated policy
        self.assertNotIn("aggregate_severity", final_state)
        self.assertNotIn("selected_action", final_state)


if __name__ == "__main__":
    unittest.main()
