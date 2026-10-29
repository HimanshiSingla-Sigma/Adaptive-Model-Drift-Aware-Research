"""AMDA Remediation Phases 1-2: regression tests for confirmed security, persistence and drift defects.

Each test maps to a gap ID in AMDA_IMPLEMENTATION_GAP_ANALYSIS.md.
"""

from __future__ import annotations
import io
import os
import json
import uuid
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import joblib
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from amda.api.app import app
from amda.api import security
from amda.api.security import create_access_token, get_jwt_secret, DEV_JWT_SECRET
from amda.api.routes import automl as automl_routes
from amda.persistence.repository import AMDARepository, PersistenceError
from amda.models.artifacts import safe_load_artifact, UnsafeArtifactError, file_sha256
from amda.models.registry import ModelRegistry
from amda.monitoring.drift_metrics import calculate_feature_drift
from amda.services.monitoring_service import _encode_labels


def _csv_bytes(df: pd.DataFrame) -> io.BytesIO:
    buf = io.BytesIO()
    df.to_csv(buf, index=False)
    buf.seek(0)
    return buf


class TestRemediationPhase12(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.repo = AMDARepository()
        cls.user_id = str(uuid.uuid4())
        cls.headers = {"Authorization": "Bearer " + create_access_token(
            user_id=cls.user_id, email="remediation12@example.com", display_name="Remediation 12",
        )}
        cls.other_headers = {"Authorization": "Bearer " + create_access_token(
            user_id=str(uuid.uuid4()), email="intruder12@example.com", display_name="Intruder",
        )}

    # ------------------------------------------------------------------ helpers
    def _project(self, name: str) -> str:
        res = self.client.post("/api/v1/projects", json={"name": name}, headers=self.headers)
        self.assertEqual(res.status_code, 201, res.text)
        return str(res.json()["id"])

    def _upload_ui(self, project_id: str, df: pd.DataFrame, name: str) -> dict:
        res = self.client.post(
            "/api/v1/automl/upload-dataset",
            data={"project_id": project_id},
            files={"file": (f"{name}.csv", _csv_bytes(df), "text/csv")},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def _train(self, project_id: str, dataset_path: str, target: str) -> dict:
        res = self.client.post(
            "/api/v1/automl/run-pipeline",
            json={"dataset_id": dataset_path, "target_column": target, "model_type": "decision_tree",
                  "project_id": project_id},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    @staticmethod
    def _string_label_frame(n: int, seed: int, shift: float = 0.0) -> pd.DataFrame:
        rng = np.random.default_rng(seed)
        x1 = rng.normal(shift, 1.0, n)
        x2 = rng.normal(0.0, 1.0, n)
        label = np.where(x1 + 0.2 * x2 > shift, "yes", "no")
        return pd.DataFrame({"x1": x1, "x2": x2, "outcome": label})

    # ------------------------------------------------------------------ G3 JWT
    def test_g3_no_publicly_known_dev_secret_without_configuration(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AMDA_JWT_SECRET", None)
            os.environ.pop("JWT_SECRET", None)
            s1 = get_jwt_secret(env="development")
            s2 = get_jwt_secret(env="development")
        self.assertNotEqual(s1, DEV_JWT_SECRET)
        self.assertNotEqual(s1, s2, "Unconfigured secret must be ephemeral, not a fixed constant")
        self.assertGreaterEqual(len(s1), 32)

    def test_g3_token_forged_with_dev_secret_is_rejected(self):
        import jwt as pyjwt
        forged = pyjwt.encode(
            {"sub": "attacker", "email": "a@x.io", "iss": security.JWT_ISSUER},
            DEV_JWT_SECRET, algorithm="HS256",
        )
        if security.JWT_SECRET == DEV_JWT_SECRET:
            self.skipTest("Environment explicitly configures the dev secret")
        res = self.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"})
        self.assertEqual(res.status_code, 401)

    # ------------------------------------------------------------------ G4 ownerless projects
    def test_g4_ownerless_project_is_not_public(self):
        ownerless = self.repo.insert("projects", {"name": "Ownerless", "slug": "ownerless"})
        res = self.client.get(f"/api/v1/projects/{ownerless['id']}", headers=self.headers)
        self.assertEqual(res.status_code, 403)

    # ------------------------------------------------------------------ G1 strict persistence
    def test_g1_supabase_failure_raises_instead_of_silent_memory_write(self):
        failing = mock.MagicMock()
        failing.table.return_value.insert.return_value.execute.side_effect = RuntimeError("relation does not exist")
        repo = AMDARepository(mode="local_memory")
        repo.mode, repo.client = "supabase_cloud", failing
        marker = f"strict_{uuid.uuid4().hex}"
        with mock.patch.dict(os.environ, {"AMDA_ALLOW_LOCAL_FALLBACK": ""}):
            with self.assertRaises(PersistenceError):
                repo.insert("projects", {"name": marker})
        self.assertEqual(repo.local.select("projects", {"name": marker}), [], "No silent local write")

    def test_g1_empty_insert_result_is_a_failure(self):
        empty = mock.MagicMock()
        empty.table.return_value.insert.return_value.execute.return_value = mock.MagicMock(data=[])
        repo = AMDARepository(mode="local_memory")
        repo.mode, repo.client = "supabase_cloud", empty
        with mock.patch.dict(os.environ, {"AMDA_ALLOW_LOCAL_FALLBACK": ""}):
            with self.assertRaises(PersistenceError):
                repo.insert("projects", {"name": "rls_blocked"})

    def test_g1_legacy_fallback_only_with_explicit_opt_in(self):
        failing = mock.MagicMock()
        failing.table.return_value.insert.return_value.execute.side_effect = RuntimeError("down")
        repo = AMDARepository(mode="local_memory")
        repo.mode, repo.client = "supabase_cloud", failing
        marker = f"optin_{uuid.uuid4().hex}"
        with mock.patch.dict(os.environ, {"AMDA_ALLOW_LOCAL_FALLBACK": "true"}):
            rec = repo.insert("projects", {"name": marker})
        self.assertEqual(rec["name"], marker)

    def test_g1_supabase_mode_without_client_raises(self):
        repo = AMDARepository(mode="local_memory")
        repo.mode, repo.client = "supabase_cloud", None
        with mock.patch.dict(os.environ, {"AMDA_ALLOW_LOCAL_FALLBACK": ""}):
            with self.assertRaises(PersistenceError):
                repo.select("projects")

    # ------------------------------------------------------------------ G8 artifact loading
    def test_g8_artifact_outside_trusted_roots_is_refused(self):
        outside = Path(tempfile.mkdtemp(prefix="amda_untrusted_")) / "model.joblib"
        joblib.dump({"x": 1}, outside)
        with self.assertRaises(UnsafeArtifactError):
            safe_load_artifact(outside)

    def test_g8_tampered_registry_artifact_is_refused(self):
        registry = ModelRegistry(base_storage_dir=tempfile.mkdtemp(prefix="amda_reg_"))
        reg = registry.register_model(
            model_name="m", model_obj={"weights": [1, 2]}, preprocessor_obj={"p": 1},
            metrics={}, feature_schema={}, project_id="p1",
        )
        self.assertEqual(safe_load_artifact(reg.artifact_path), {"weights": [1, 2]})
        joblib.dump({"weights": "malicious"}, reg.artifact_path)
        with self.assertRaises(UnsafeArtifactError):
            safe_load_artifact(reg.artifact_path)

    # ------------------------------------------------------------------ G14 registry lost updates
    def test_g14_concurrent_registry_instances_do_not_lose_entries(self):
        base = tempfile.mkdtemp(prefix="amda_reg_lost_")
        reg_a, reg_b = ModelRegistry(base_storage_dir=base), ModelRegistry(base_storage_dir=base)
        a = reg_a.register_model("ma", {"a": 1}, {"p": 1}, {}, {}, project_id="pa")
        b = reg_b.register_model("mb", {"b": 1}, {"p": 1}, {}, {}, project_id="pb")
        manifest = json.loads((Path(base) / "registry_manifest.json").read_text())
        self.assertIn(a.model_id, manifest)
        self.assertIn(b.model_id, manifest)

    def test_g15_promote_sync_finds_entry_by_artifact_path(self):
        base = tempfile.mkdtemp(prefix="amda_reg_sync_")
        reg = ModelRegistry(base_storage_dir=base)
        champ = reg.register_model("model", {"c": 1}, {"p": 1}, {}, {}, status="active", project_id="px")
        cand = reg.register_model("candidate_model", {"n": 1}, {"p": 1}, {}, {}, project_id="px")
        found = reg.find_by_artifact_path(cand.artifact_path)
        self.assertEqual(found.model_id, cand.model_id)
        reg.promote_to_active(found.model_id)
        manifest = json.loads((Path(base) / "registry_manifest.json").read_text())
        self.assertEqual(manifest[cand.model_id]["status"], "active")
        self.assertEqual(manifest[champ.model_id]["status"], "archived", "One active entry per project")

    # ------------------------------------------------------------------ G5 / G33 upload endpoint
    def test_g5_ui_upload_enforces_size_limit(self):
        pid = self._project("Upload Limit")
        with mock.patch.object(automl_routes, "MAX_UPLOAD_SIZE", 64):
            res = self.client.post(
                "/api/v1/automl/upload-dataset",
                data={"project_id": pid},
                files={"file": ("big.csv", _csv_bytes(self._string_label_frame(50, 1)), "text/csv")},
                headers=self.headers,
            )
        self.assertEqual(res.status_code, 413)

    def test_g5_ui_upload_records_real_sha256(self):
        pid = self._project("Upload Hash")
        df = self._string_label_frame(40, 2)
        preview = self._upload_ui(pid, df, "hashme")
        path = preview["dataset_id"]
        dvs = self.repo.select("dataset_versions", filters={"storage_path": path})
        self.assertEqual(len(dvs), 1)
        self.assertEqual(dvs[0]["sha256_hash"], file_sha256(path))

    def test_g33_duplicate_header_columns_rejected(self):
        pid = self._project("Dup Columns")
        raw = io.BytesIO(b"a,a,target\n1,2,0\n3,4,1\n")
        res = self.client.post(
            "/api/v1/automl/upload-dataset",
            data={"project_id": pid},
            files={"file": ("dup.csv", raw, "text/csv")},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("duplicate", res.json()["detail"].lower())

    # ------------------------------------------------------------------ G6 / G7 access control
    def test_g6_dataset_without_project_is_not_readable(self):
        ds = self.repo.insert("datasets", {"name": "orphan", "target_column": "y"})
        res = self.client.get(f"/api/v1/datasets/{ds['id']}", headers=self.headers)
        self.assertEqual(res.status_code, 403)

    def test_g7_policy_evaluate_requires_authentication(self):
        res = self.client.post("/api/v1/policy/evaluate", json={"drift_severity": 0.2})
        self.assertEqual(res.status_code, 401)

    # ------------------------------------------------------------------ G9 KS significance
    def test_g9_ks_flag_uses_significance_level_not_weight(self):
        rng = np.random.default_rng(7)
        ref, cur = rng.normal(0, 1, 300), rng.normal(0, 1, 300)
        score = calculate_feature_drift(ref, cur, "x", alpha_ks=0.05)
        if 0.05 <= score.ks_p_value < 0.40:
            self.assertFalse(score.is_ks_drift)
        flags = sum(
            calculate_feature_drift(rng.normal(0, 1, 300), rng.normal(0, 1, 300), "x", alpha_ks=0.05).is_ks_drift
            for _ in range(100)
        )
        self.assertLess(flags, 15, "Null false-positive rate must be near the 5% significance level")

    # ------------------------------------------------------------------ G11 label encoding
    def test_g11_string_labels_map_through_training_classes(self):
        encoded, status = _encode_labels(pd.Series(["yes", "no", "yes", None, "maybe"]), ["no", "yes"], model=None)
        self.assertEqual(status, "MAPPED_VIA_TRAINING_CLASSES")
        self.assertEqual(list(encoded[:3]), [1.0, 0.0, 1.0])
        self.assertTrue(np.isnan(encoded[3]) and np.isnan(encoded[4]))

    def test_g11_unmappable_legacy_string_labels_are_not_scored(self):
        legacy_model = mock.MagicMock(classes_=np.array([0, 1]))
        encoded, status = _encode_labels(pd.Series(["yes", "no"]), None, legacy_model)
        self.assertIsNone(encoded)
        self.assertEqual(status, "LABELS_UNMAPPABLE")

    # ------------------------------------------------------------------ G10/G11/G12 end-to-end
    def test_g10_g11_g12_project_reference_and_string_label_performance(self):
        pid = self._project("Reference Provenance")
        train_df = self._string_label_frame(200, 11)
        preview = self._upload_ui(pid, train_df, "train_strings")
        result = self._train(pid, preview["dataset_id"], "outcome")

        ref = self.repo.get_reference_state(pid)
        source = ref["metadata"]["reference_source"]
        self.assertEqual(source["type"], "upload")
        self.assertEqual(source["sha256"], file_sha256(preview["dataset_id"]))
        self.assertEqual(ref["metadata"]["target_classes"], ["no", "yes"])
        dv = self.repo.get_by_id("dataset_versions", result["persisted_ids"]["dataset_version_id"])
        self.assertEqual(dv["storage_path"], preview["dataset_id"], "Training is linked to the real uploaded file")

        # Same-distribution labelled batch: string labels must be scored correctly (not ~0 accuracy)
        mon_df = self._string_label_frame(120, 12)
        mon = self._upload_ui(pid, mon_df, "mon_strings")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon["dataset_id"]},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        uuid.UUID(body["monitoring_run_id"])  # G2: monitoring run ids are UUIDs
        perf = body["performance"]
        self.assertTrue(perf["labels_available"])
        self.assertGreater(perf["current_metrics"]["accuracy"], 0.7)
        run = self.repo.get_monitoring_run(body["monitoring_run_id"])
        self.assertEqual(run["calculation_config"]["ks_significance"], 0.05)

    def test_g10_missing_reference_is_explicit_not_a_sample_substitute(self):
        pid = self._project("Reference Missing")
        preview = self._upload_ui(pid, self._string_label_frame(120, 21), "train_then_delete")
        self._train(pid, preview["dataset_id"], "outcome")
        mon = self._upload_ui(pid, self._string_label_frame(60, 22), "mon_after_delete")
        Path(preview["dataset_id"]).unlink()
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon["dataset_id"]},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 409)
        self.assertIn("REFERENCE_UNAVAILABLE", res.json()["detail"])

    def test_g10_modified_reference_file_is_rejected(self):
        pid = self._project("Reference Modified")
        preview = self._upload_ui(pid, self._string_label_frame(120, 31), "train_then_modify")
        self._train(pid, preview["dataset_id"], "outcome")
        with open(preview["dataset_id"], "a", encoding="utf-8") as f:
            f.write("9.9,9.9,yes\n")
        mon = self._upload_ui(pid, self._string_label_frame(60, 32), "mon_after_modify")
        res = self.client.post(
            "/api/v1/monitoring/evaluate",
            json={"project_id": pid, "dataset_id": mon["dataset_id"]},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 409)
        self.assertIn("modified", res.json()["detail"])

    # ------------------------------------------------------------------ G17 / G18 truthful records
    def test_g17_xai_record_uses_features_and_real_llm_flag(self):
        pid = self._project("XAI Truth")
        preview = self._upload_ui(pid, self._string_label_frame(120, 41), "xai_train")
        result = self._train(pid, preview["dataset_id"], "outcome")
        run_id = result["persisted_ids"]["workflow_run_id"]
        xai = self.repo.select("xai_explanations", filters={"run_id": run_id})[0]
        self.assertTrue(set(xai["shap_summary"]["top_features"]).issubset({"x1", "x2"}))
        self.assertEqual(xai["is_llm_generated"], result["is_llm_generated"])

    def test_g18_project_status_reports_no_fabricated_metrics(self):
        pid = self._project("No Fake Metrics")
        preview = self._upload_ui(pid, self._string_label_frame(120, 51), "status_train")
        self._train(pid, preview["dataset_id"], "outcome")
        champ = self.repo.get_champion_model_version(pid)[1]
        self.repo.update("model_versions", str(champ["id"]), {"metrics": {}})
        res = self.client.get(f"/api/v1/automl/project-status?project_id={pid}", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        self.assertIsNone(res.json()["champion_model"]["macro_f1"])
        self.assertIsNone(res.json()["champion_model"]["accuracy"])


if __name__ == "__main__":
    unittest.main()
