"""Decision U10 (2026-10-29): gated bootstrap registration of the first champion.

- First model: champion only if its macro-F1 beats the training-majority baseline with 95% CI_lower > 0.
- Later trainings in a project with a champion: CANDIDATE, evaluated with multi_metric_v1, promoted explicitly.
- Registration is atomic: a project can never end up with zero or two champions from training.
"""

from __future__ import annotations
import io
import uuid
import threading
import unittest

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from amda.api.app import app
from amda.api.security import create_access_token
from amda.persistence.repository import AMDARepository, ChampionSwapClientError
from amda.services.candidate_evaluation_policy import evaluate_bootstrap_gate


def learnable(n: int, seed: int, noise: float = 0.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x1, x2 = rng.normal(0, 1, n), rng.normal(0, 1, n)
    y = (x1 > 0).astype(int)
    flip = rng.random(n) < noise
    y[flip] = 1 - y[flip]
    return pd.DataFrame({"x1": x1, "x2": x2, "label": y})


def pure_noise(n: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return pd.DataFrame({"x1": rng.normal(0, 1, n), "x2": rng.normal(0, 1, n), "label": rng.integers(0, 2, n)})


class TestBootstrapGateUnit(unittest.TestCase):
    def test_good_model_passes(self):
        y = np.array([0, 1] * 30)
        res = evaluate_bootstrap_gate(y, y, majority_class=0)
        self.assertTrue(res["passed"])
        self.assertGreater(res["ci_lower"], 0)
        self.assertEqual(res["policy_version"], "bootstrap_chance_v1")

    def test_majority_only_model_fails(self):
        y = np.array([0, 1] * 30)
        res = evaluate_bootstrap_gate(y, np.zeros_like(y), majority_class=0)
        self.assertFalse(res["passed"])
        self.assertIn("BOOTSTRAP_GATE_FAILED", res["rejection_reasons"][0])

    def test_random_guessing_does_not_pass(self):
        """U15: a model that guesses at random beats the majority-class baseline on macro-F1 but not chance."""
        rng = np.random.default_rng(5)
        y = rng.integers(0, 2, 300)
        passes = sum(evaluate_bootstrap_gate(y, np.random.default_rng(s).integers(0, 2, 300), 0, class_prior=[0.5, 0.5])["passed"]
                     for s in range(40))
        self.assertLessEqual(passes, 2)   # about 2.5% expected by chance

    def test_chance_baseline_value(self):
        y = np.array([0] * 60 + [1] * 40)
        res = evaluate_bootstrap_gate(y, y, majority_class=0, class_prior=[0.6, 0.4])
        self.assertAlmostEqual(res["baseline_macro_f1"], 0.5, places=4)   # p = q -> F1_k = p_k, mean = 0.5
        self.assertTrue(res["passed"])

    def test_small_holdout_is_inconclusive(self):
        y = np.array([0, 1] * 5)
        res = evaluate_bootstrap_gate(y, y, majority_class=0)
        self.assertFalse(res["passed"])
        self.assertEqual(res["terminal_outcome"], "INCONCLUSIVE_INSUFFICIENT_DATA")

    def test_deterministic(self):
        rng = np.random.default_rng(1)
        y, p = rng.integers(0, 2, 80), rng.integers(0, 2, 80)
        self.assertEqual(evaluate_bootstrap_gate(y, p, 0), evaluate_bootstrap_gate(y, p, 0))


class TestAtomicBootstrapRegistration(unittest.TestCase):
    def setUp(self):
        self.repo = AMDARepository(mode="local_memory")
        self.pid = str(uuid.uuid4())
        self.model_id = str(self.repo.register_model(self.pid, "ds", "m", "binary_classification")["id"])

    def test_second_bootstrap_is_refused(self):
        self.repo.create_bootstrap_champion_version(self.pid, model_id=self.model_id, version_number=1, storage_path="a")
        with self.assertRaises(ChampionSwapClientError):
            self.repo.create_bootstrap_champion_version(self.pid, model_id=self.model_id, version_number=2, storage_path="b")

    def test_concurrent_bootstraps_produce_exactly_one_champion(self):
        errors, barrier = [], threading.Barrier(8)

        def worker(i: int) -> None:
            barrier.wait()
            try:
                self.repo.create_bootstrap_champion_version(
                    self.pid, model_id=self.model_id, version_number=i + 1, storage_path=f"p{i}"
                )
            except ChampionSwapClientError as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        champions = self.repo.select("model_versions", {"project_id": self.pid, "is_champion": True})
        self.assertEqual(len(champions), 1)
        self.assertEqual(len(errors), 7)


class TestBootstrapGateAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.repo = AMDARepository()
        cls.h = {"Authorization": "Bearer " + create_access_token(
            user_id=str(uuid.uuid4()), email="u10@example.com", display_name="U10",
        )}

    def _project(self, name: str) -> str:
        res = self.client.post("/api/v1/projects", json={"name": name}, headers=self.h)
        self.assertEqual(res.status_code, 201, res.text)
        return str(res.json()["id"])

    def _train(self, pid: str, df: pd.DataFrame, name: str) -> dict:
        buf = io.BytesIO()
        df.to_csv(buf, index=False)
        buf.seek(0)
        up = self.client.post("/api/v1/automl/upload-dataset", data={"project_id": pid},
                              files={"file": (f"{name}.csv", buf, "text/csv")}, headers=self.h)
        self.assertEqual(up.status_code, 200, up.text)
        res = self.client.post("/api/v1/automl/run-pipeline", json={
            "dataset_id": up.json()["dataset_id"], "target_column": "label",
            "model_type": "decision_tree", "project_id": pid,
        }, headers=self.h)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_first_model_passing_gate_becomes_champion(self):
        pid = self._project("U10 Bootstrap Pass")
        res = self._train(pid, learnable(300, 1), "good")
        self.assertEqual(res["champion_status"], "CHAMPION_BOOTSTRAPPED")
        self.assertTrue(res["bootstrap_gate"]["passed"])
        champ = self.repo.get_champion_model_version(pid)[1]
        self.assertEqual(str(champ["id"]), res["persisted_ids"]["model_version_id"])
        promos = self.repo.list_champion_promotions(pid)
        self.assertTrue(any((p.get("metadata") or {}).get("kind") == "BOOTSTRAP" for p in promos))

    def test_first_model_failing_gate_is_not_champion(self):
        pid = self._project("U10 Bootstrap Reject")
        res = self._train(pid, pure_noise(300, 2), "noise")
        self.assertEqual(res["champion_status"], "BOOTSTRAP_REJECTED")
        self.assertIsNone(self.repo.get_champion_model_version(pid))
        self.assertEqual(self.repo.get_by_id("projects", pid)["lifecycle_status"], "TRAINING_GATE_FAILED")
        mv = self.repo.get_by_id("model_versions", res["persisted_ids"]["model_version_id"])
        self.assertEqual(mv["status"], "rejected")
        self.assertIsNone(self.repo.get_reference_state(pid, model_version_id=str(mv["id"])))

    def test_retraining_with_champion_creates_validated_candidate_then_explicit_promotion(self):
        pid = self._project("U10 Candidate Promote")
        # 25% label noise: better than chance (U15) yet clearly beatable by a model trained on clean data.
        # At 30% the 60-row holdout cannot show the model beats chance (U15 rejects it); at 20% the noisy model already
        # learns the boundary (0.99 on clean data), so a clean model cannot add the required 0.01.
        first = self._train(pid, learnable(300, 3, noise=0.25), "noisy_first")
        self.assertEqual(first["champion_status"], "CHAMPION_BOOTSTRAPPED")
        champ_before = str(self.repo.get_champion_model_version(pid)[1]["id"])

        second = self._train(pid, learnable(600, 4), "clean_second")
        ev = second["candidate_evaluation"]
        self.assertEqual(second["champion_status"], "CANDIDATE_VALIDATED", ev.get("rejection_reasons"))
        self.assertEqual(str(self.repo.get_champion_model_version(pid)[1]["id"]), champ_before,
                         "Training never replaces an existing champion")

        self.client.post(f"/api/v1/adaptation/projects/{pid}/policies/approve",
                         json={"policy_version": "multi_metric_v1"}, headers=self.h)
        promo = self.client.post("/api/v1/adaptation/models/promote", json={
            "project_id": pid,
            "candidate_model_version_id": ev["candidate_model_version_id"],
            "expected_current_champion_version_id": ev["source_champion_version_id"],
            "expected_evidence_fingerprint": ev["evidence_fingerprint"],
            "promotion_reason": "Manual training candidate passed multi_metric_v1",
        }, headers=self.h)
        self.assertEqual(promo.status_code, 200, promo.text)
        self.assertEqual(str(self.repo.get_champion_model_version(pid)[1]["id"]), ev["candidate_model_version_id"])

    def test_worse_candidate_is_rejected_and_champion_kept(self):
        pid = self._project("U10 Candidate Reject")
        self._train(pid, learnable(400, 5), "clean_first")
        champ_before = str(self.repo.get_champion_model_version(pid)[1]["id"])
        second = self._train(pid, learnable(400, 6, noise=0.45), "noisy_second")
        self.assertEqual(second["champion_status"], "CANDIDATE_REJECTED")
        self.assertEqual(str(self.repo.get_champion_model_version(pid)[1]["id"]), champ_before)
        cand = self.repo.get_by_id("model_versions", second["candidate_evaluation"]["candidate_model_version_id"])
        self.assertEqual(cand["status"], "rejected")

    def test_incompatible_candidate_is_not_comparable(self):
        pid = self._project("U10 Candidate Incompatible")
        self._train(pid, learnable(300, 7), "first")
        other = learnable(300, 8).rename(columns={"x2": "x3"})
        second = self._train(pid, other, "other_schema")
        self.assertEqual(second["champion_status"], "CANDIDATE_INCOMPATIBLE")


if __name__ == "__main__":
    unittest.main()
