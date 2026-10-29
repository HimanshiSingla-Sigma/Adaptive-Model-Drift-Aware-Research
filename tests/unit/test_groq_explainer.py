"""Unit tests for Groq LLM interpretation and deterministic fallback synthesizer."""

import unittest
import sys
from pathlib import Path

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.agents.groq_client import synthesize_deterministic_evidence
from amda.agents.explainer import explain_adaptation_evidence


class TestGroqExplainer(unittest.TestCase):
    def setUp(self):
        self.evidence_payload = {
            "run_id": "test_run_123",
            "model_name": "RandomForestClassifier",
            "decision": {
                "selected_action": "RETRAIN",
                "policy_variant": "A0",
                "decision_reason": "High drift severity (S=0.1800) justifies retraining",
            },
            "drift_severity": 0.1800,
            "severity_category": "high",
            "top_drifting_features": [
                {"feature": "nswprice", "severity": 0.2500},
                {"feature": "transfer", "severity": 0.1900},
            ],
            "labels_available": True,
            "performance_degradation": 0.1250,
            "candidate_validation": {
                "passed": True,
                "gain": 0.0450,
            },
        }

    def test_synthesize_deterministic_evidence(self):
        """Verifies deterministic synthesizer outputs exact numerical evidence without LLM."""
        summary = synthesize_deterministic_evidence(self.evidence_payload)

        self.assertIn("RETRAIN", summary)
        self.assertIn("A0", summary)
        self.assertIn("0.1800", summary)
        self.assertIn("HIGH", summary)
        self.assertIn("nswprice", summary)
        self.assertIn("+0.1250", summary)
        self.assertIn("+0.0450", summary)
        self.assertIn("PASSED", summary)

    def test_no_candidate_is_not_reported_as_rejected(self):
        """A SKIP trains no candidate, so the summary must not claim a failed validation."""
        payload = dict(self.evidence_payload, candidate_validation=None)
        payload["decision"] = dict(payload["decision"], selected_action="SKIP")
        summary = synthesize_deterministic_evidence(payload)
        self.assertNotIn("REJECTED", summary)
        self.assertIn("Not run (no candidate trained", summary)

    def test_explain_adaptation_evidence_fallback(self):
        """When GROQ_API_KEY is unset or invalid, gracefully returns deterministic synthesis."""
        out = explain_adaptation_evidence(self.evidence_payload, groq_model="mock-model")

        self.assertIsNotNone(out.summary_markdown)
        self.assertIn("RETRAIN", out.summary_markdown)
        self.assertFalse(out.is_llm_generated)


if __name__ == "__main__":
    unittest.main()
