"""End-to-end lifecycle tests for AMDA policy v1.1 through the public API.

Scenario 3: concept drift with labels -> RETRAIN on the labelled batch (window, U13) -> candidate gate -> promotion,
            after which the new champion keeps being monitored (G38).
Scenario 4: recurring regime A -> B -> A -> REUSE of the validated historical champion.
"""

from __future__ import annotations
import io
import uuid
import unittest

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from amda.api.app import app
from amda.api.security import create_access_token
from amda.persistence.repository import AMDARepository


def regime(n: int, seed: int, inverted: bool) -> pd.DataFrame:
    """Regime A: x2 ~ N(0,1), y = x1 > 0. Regime B: x2 ~ N(5,1) (covariate shift), y = x1 < 0 (concept shift)."""
    rng = np.random.default_rng(seed)
    x1 = rng.normal(0.0, 1.0, n)
    x2 = rng.normal(5.0 if inverted else 0.0, 1.0, n)
    y = (x1 < 0) if inverted else (x1 > 0)
    return pd.DataFrame({"x1": x1, "x2": x2, "label": y.astype(int)})


class TestPolicyV11Lifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.repo = AMDARepository()
        cls.user_id = str(uuid.uuid4())
        cls.h = {"Authorization": "Bearer " + create_access_token(
            user_id=cls.user_id, email="lifecycle11@example.com", display_name="Lifecycle",
        )}

    # ------------------------------------------------------------------ helpers
    def _project(self, name: str) -> str:
        res = self.client.post("/api/v1/projects", json={"name": name}, headers=self.h)
        self.assertEqual(res.status_code, 201, res.text)
        return str(res.json()["id"])

    def _upload(self, pid: str, df: pd.DataFrame, name: str) -> str:
        buf = io.BytesIO()
        df.to_csv(buf, index=False)
        buf.seek(0)
        res = self.client.post("/api/v1/automl/upload-dataset", data={"project_id": pid},
                               files={"file": (f"{name}.csv", buf, "text/csv")}, headers=self.h)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["dataset_id"]

    def _train(self, pid: str, df: pd.DataFrame, name: str, model_type: str = "decision_tree") -> dict:
        path = self._upload(pid, df, name)
        res = self.client.post("/api/v1/automl/run-pipeline", json={
            "dataset_id": path, "target_column": "label", "model_type": model_type, "project_id": pid,
        }, headers=self.h)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def _monitor_and_decide(self, pid: str, df: pd.DataFrame, name: str) -> tuple:
        path = self._upload(pid, df, name)
        mon = self.client.post("/api/v1/monitoring/evaluate", json={"project_id": pid, "dataset_id": path}, headers=self.h)
        self.assertEqual(mon.status_code, 200, mon.text)
        run_id = mon.json()["monitoring_run_id"]
        dec = self.client.post("/api/v1/adaptation/decide", json={"project_id": pid, "monitoring_run_id": run_id}, headers=self.h)
        self.assertEqual(dec.status_code, 200, dec.text)
        return mon.json(), dec.json()

    def _approve_and_run(self, decision: dict) -> dict:
        app_res = self.client.post(f"/api/v1/adaptation/decisions/{decision['id']}/approve",
                                   json={"expected_fingerprint": decision["evidence_fingerprint"]}, headers=self.h)
        self.assertEqual(app_res.status_code, 200, app_res.text)
        job = self.client.post("/api/v1/adaptation/executions/start",
                               json={"execution_id": app_res.json()["id"]}, headers=self.h).json()
        self.assertEqual(job["status"], "SUCCEEDED", job.get("error_details"))
        return job

    def _promote(self, pid: str, job: dict) -> dict:
        pol = self.client.post(f"/api/v1/adaptation/projects/{pid}/policies/approve",
                               json={"policy_version": "macro_f1_v2"}, headers=self.h)
        self.assertEqual(pol.status_code, 200, pol.text)
        res = self.client.post("/api/v1/adaptation/models/promote", json={
            "project_id": pid,
            "candidate_model_version_id": job["candidate_model_version_id"],
            "expected_current_champion_version_id": job["source_champion_version_id"],
            "expected_evidence_fingerprint": job["evidence_fingerprint"],
            "promotion_reason": "Passed macro_f1_v2 gate under policy v1.1",
        }, headers=self.h)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    # ------------------------------------------------------------------ scenarios
    def test_scenario1_no_drift_does_not_adapt(self):
        pid = self._project("v11 No Drift")
        self._train(pid, regime(300, 1, inverted=False), "a_train")
        mon, dec = self._monitor_and_decide(pid, regime(200, 2, inverted=False), "a_batch")
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertIn(dec["reason_codes"][0], ("SKIP_STABLE_STREAM", "SKIP_VIRTUAL_DRIFT_CONFIRMED"))

    def test_scenario7_missing_labels_do_not_trigger_adaptation(self):
        pid = self._project("v11 Missing Labels")
        self._train(pid, regime(300, 3, inverted=False), "a_train")
        unlabelled = regime(200, 4, inverted=True).drop(columns=["label"])
        mon, dec = self._monitor_and_decide(pid, unlabelled, "b_unlabelled")
        self.assertIn(mon["drift_report"]["severity_category"], ("moderate", "high"))
        self.assertEqual(dec["selected_action"], "SKIP")
        self.assertIn("SKIP_UNSUPERVISED_DRIFT_UNVERIFIED", dec["reason_codes"])

    def test_scenario3_concept_drift_retrain_promote_and_keep_monitoring(self):
        pid = self._project("v11 Concept Drift")
        self._train(pid, regime(300, 5, inverted=False), "a_train")
        champ_before = self.repo.get_champion_model_version(pid)[1]

        mon, dec = self._monitor_and_decide(pid, regime(200, 6, inverted=True), "b_batch")
        self.assertEqual(dec["selected_action"], "RETRAIN", dec["decision_reason"])
        self.assertIn("RETRAIN_MEASURED_DEGRADATION", dec["reason_codes"])
        self.assertEqual(dec["evidence_snapshot"]["evidence_label"], "PERFORMANCE_DEGRADATION")

        job = self._approve_and_run(dec)
        metrics = job["execution_metrics"]
        self.assertTrue(metrics["passed_validation"], metrics.get("rejection_reasons"))
        cand = self.repo.get_by_id("model_versions", job["candidate_model_version_id"])
        comp = cand["hyperparameters"]["training_composition"]
        self.assertEqual((comp["reference_rows"], comp["batch_labelled_rows"]), (0, 200), "U13: trained on the batch window only")
        self.assertEqual(str(self.repo.get_champion_model_version(pid)[1]["id"]), str(champ_before["id"]),
                         "RETRAIN alone never changes the champion")

        self._promote(pid, job)
        new_champ = self.repo.get_champion_model_version(pid)[1]
        self.assertEqual(str(new_champ["id"]), job["candidate_model_version_id"])

        # G38: the promoted champion has its own reference, so monitoring and decisions continue
        mon2, dec2 = self._monitor_and_decide(pid, regime(200, 7, inverted=True), "b_batch_2")
        self.assertEqual(mon2["champion_model"]["id"], str(new_champ["model_id"]))
        self.assertFalse(any(code.startswith("ERR_") for code in dec2["reason_codes"]), dec2["reason_codes"])
        self.assertEqual(dec2["selected_action"], "SKIP", "Retrained champion handles regime B")

    def test_u16_outcomes_are_recorded_once_and_scale_the_benefit(self):
        pid = self._project("v13 Action Outcomes")
        self._train(pid, regime(300, 61, inverted=False), "a_train")
        first = regime(200, 62, inverted=True)
        _, dec = self._monitor_and_decide(pid, first, "b1")
        snap = dec["evidence_snapshot"]
        self.assertEqual(dec["selected_action"], "RETRAIN")
        self.assertEqual((snap["recovery_fractions"]["RETRAIN"], snap["action_outcomes"]), (1.0, []), "cold start")
        job = self._approve_and_run(dec)              # trained, not promoted: still scored on the next batch

        # The triggering batch again: the candidate was trained on it, so it may not serve as evidence
        _, again = self._monitor_and_decide(pid, first, "b1_again")
        self.assertEqual(again["evidence_snapshot"]["action_outcomes"], [])

        _, dec2 = self._monitor_and_decide(pid, regime(200, 63, inverted=True), "b2")
        used = dec2["evidence_snapshot"]["action_outcomes"]
        self.assertEqual([(o["execution_id"], o["action"], o["batches_ago"]) for o in used], [(job["id"], "RETRAIN", 0)])
        self.assertAlmostEqual(used[0]["realised_gain"], used[0]["candidate_macro_f1"] - used[0]["champion_macro_f1"], 5)
        self.assertGreater(used[0]["realised_gain"], 0.5, "the regime B candidate clearly beats the regime A champion")
        stored = self.repo.get_adaptation_execution(job["id"])["execution_metrics"]
        self.assertEqual(stored["next_batch_outcome"]["monitoring_run_id"], dec2["monitoring_run_id"])
        self.assertTrue(stored["candidate_trained"], "the original execution metrics are kept")

        # Back in regime A the candidate is worse: the batch after b2 does not overwrite the recorded outcome
        _, dec3 = self._monitor_and_decide(pid, regime(200, 64, inverted=False), "a3")
        self.assertEqual(dec3["evidence_snapshot"]["action_outcomes"][0]["realised_gain"], used[0]["realised_gain"])
        self.assertEqual(dec3["evidence_snapshot"]["action_outcomes"][0]["batches_ago"], 1)

    def test_u16_a_retrain_that_did_not_help_lowers_the_next_benefit(self):
        pid = self._project("v13 Failed Retrain")
        self._train(pid, regime(300, 71, inverted=False), "a_train")
        rng = np.random.default_rng(72)
        noise = lambda seed: regime(200, seed, inverted=False).assign(label=rng.integers(0, 2, 200))   # nothing to learn
        _, dec = self._monitor_and_decide(pid, noise(73), "n1")
        self.assertEqual(dec["selected_action"], "RETRAIN")
        self._approve_and_run(dec)
        _, dec2 = self._monitor_and_decide(pid, noise(74), "n2")
        snap = dec2["evidence_snapshot"]
        self.assertLess(snap["recovery_fractions"]["RETRAIN"], 0.6)
        self.assertEqual(snap["recovery_fractions"]["UPDATE"], 1.0, "other actions are unaffected")
        lb = snap["decision_state"]["degradation_quantiles"][5]
        self.assertAlmostEqual(snap["benefit_lower_bounds"]["RETRAIN"], snap["recovery_fractions"]["RETRAIN"] * lb, 4)

    def test_concept_reversal_with_large_reference_is_recoverable(self):
        """U13 regression: a 1200-row reference and an inverted 300-row batch. Under U9 (union training, union
        holdout) the candidate was always rejected; with the window it must pass the gate on new-regime rows."""
        pid = self._project("v11 Reversal Large Reference")
        self._train(pid, regime(1200, 51, inverted=False), "a_train_large")
        mon, dec = self._monitor_and_decide(pid, regime(300, 52, inverted=True), "b_reversal")
        self.assertEqual(dec["selected_action"], "RETRAIN", dec["decision_reason"])
        job = self._approve_and_run(dec)
        metrics = job["execution_metrics"]
        self.assertTrue(metrics["passed_validation"], metrics.get("rejection_reasons"))
        self._promote(pid, job)
        _, dec2 = self._monitor_and_decide(pid, regime(300, 53, inverted=True), "b_reversal_2")
        self.assertEqual(dec2["selected_action"], "SKIP", "The promoted model handles the new regime")

    def test_scenario4_recurring_regime_reuses_historical_champion(self):
        pid = self._project("v11 Recurring A-B-A")
        # Random Forest: its measured REUSE cost (0.29 of a retrain, U14) makes reuse clearly cheaper than retraining.
        # For a Decision Tree reuse costs about as much as a retrain, so RETRAIN may win (see the unit tests).
        self._train(pid, regime(300, 11, inverted=False), "a_train", model_type="random_forest")
        champ_a = self.repo.get_champion_model_version(pid)[1]
        # Regime B arrives; a model trained only on B is a candidate (U10), passes macro_f1_v2 against A on
        # B's holdout, and is promoted explicitly. A is archived with its recorded reference.
        b = self._train(pid, regime(300, 12, inverted=True), "b_train", model_type="random_forest")
        self.assertEqual(b["champion_status"], "CANDIDATE_VALIDATED", b["candidate_evaluation"].get("rejection_reasons"))
        self._promote(pid, b["candidate_evaluation"])
        champ_b = self.repo.get_champion_model_version(pid)[1]
        self.assertNotEqual(str(champ_a["id"]), str(champ_b["id"]))

        # Regime A recurs
        mon, dec = self._monitor_and_decide(pid, regime(200, 13, inverted=False), "a_again")
        self.assertEqual(dec["selected_action"], "REUSE", dec["decision_reason"])
        self.assertEqual(dec["evidence_snapshot"]["reuse_target_model_version_id"], str(champ_a["id"]))
        hist = dec["evidence_snapshot"]["decision_state"]["historical_candidates"]
        self.assertTrue(any(h["model_version_id"] == str(champ_a["id"]) and h["regime_distance"] < h["regime_threshold"] for h in hist))

        job = self._approve_and_run(dec)
        self.assertEqual(job["execution_metrics"]["action"], "REUSE")
        self.assertTrue(job["execution_metrics"]["passed_validation"], job["execution_metrics"].get("rejection_reasons"))
        self.assertFalse(job["execution_metrics"]["candidate_trained"], "REUSE does not train")
        self.assertEqual(str(self.repo.get_champion_model_version(pid)[1]["id"]), str(champ_b["id"]),
                         "Switching happens only through promotion")

        self._promote(pid, job)
        self.assertEqual(str(self.repo.get_champion_model_version(pid)[1]["id"]), str(champ_a["id"]))
        mon2, dec2 = self._monitor_and_decide(pid, regime(200, 14, inverted=False), "a_after_reuse")
        self.assertEqual(dec2["selected_action"], "SKIP")

    def test_scenario5_noisy_small_batch_without_real_change_does_not_adapt(self):
        """U3: a 60-row batch from the SAME regime with 20% label noise must not trigger adaptation."""
        pid = self._project("v11 Low Confidence")
        train = regime(400, 31, inverted=False)
        rng = np.random.default_rng(31)
        flip = rng.random(len(train)) < 0.2
        train.loc[flip, "label"] = 1 - train.loc[flip, "label"]
        self._train(pid, train, "a_noisy_train")
        for seed in (32, 33, 34):
            batch = regime(60, seed, inverted=False)
            flip_b = np.random.default_rng(seed).random(len(batch)) < 0.2
            batch.loc[flip_b, "label"] = 1 - batch.loc[flip_b, "label"]
            mon, dec = self._monitor_and_decide(pid, batch, f"a_noisy_batch_{seed}")
            self.assertEqual(dec["selected_action"], "SKIP", dec["decision_reason"])
            boot = mon["performance"]["degradation_bootstrap"]
            self.assertEqual((boot["b_replicates"], boot["seed"], len(boot["quantiles"])), (1000, 42, 101))
            self.assertEqual(dec["evidence_snapshot"]["confidence_level"], 0.95)

    def test_unsupported_update_never_reported_as_success(self):
        pid = self._project("v11 Update Unsupported")
        self._train(pid, regime(300, 21, inverted=False), "a_train")
        mon, dec = self._monitor_and_decide(pid, regime(200, 22, inverted=True), "b_batch")
        self.assertNotIn("UPDATE", dec["feasible_actions"])
        self.assertIn("partial_fit", dec["evidence_snapshot"]["rejected_reasons"]["UPDATE"])


if __name__ == "__main__":
    unittest.main()
