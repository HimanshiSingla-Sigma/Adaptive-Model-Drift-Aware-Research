"""Unit tests for durable file storage (write-through, fetch-on-miss, legacy paths, integrity, failures)."""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.storage import (  # noqa: E402
    InMemoryBlobStore,
    LocalBlobStore,
    StorageError,
    ensure_local,
    local_path_for,
    persist,
    set_store,
    storage_key,
)
from amda.models.artifacts import UnsafeArtifactError, safe_load_artifact  # noqa: E402
from amda.models.registry import ModelRegistry  # noqa: E402
from amda.integrations.mlflow import redact_uri  # noqa: E402


class _FailingStore(InMemoryBlobStore):
    def upload(self, key, local_path):
        raise ConnectionError("bucket unreachable")


class StorageTestCase(unittest.TestCase):
    """Runs each test in an empty working directory with its own artifacts and uploads roots."""

    def setUp(self):
        self._cwd = os.getcwd()
        self._env = os.environ.get("AMDA_ARTIFACTS_ROOT")
        self.tmp = Path(tempfile.mkdtemp(prefix="amda_storage_test_")).resolve()
        os.chdir(self.tmp)
        os.environ["AMDA_ARTIFACTS_ROOT"] = str(self.tmp / "artifacts")
        self.remote = InMemoryBlobStore()
        set_store(self.remote)

    def tearDown(self):
        set_store(None)
        os.chdir(self._cwd)
        if self._env is None:
            os.environ.pop("AMDA_ARTIFACTS_ROOT", None)
        else:
            os.environ["AMDA_ARTIFACTS_ROOT"] = self._env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, rel: str, data: bytes = b"payload") -> Path:
        p = self.tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p


class TestStorageKeys(StorageTestCase):
    def test_keys_for_local_roots(self):
        self.assertEqual(storage_key("artifacts/models/p1/m/v1/model.joblib"), "artifacts/models/p1/m/v1/model.joblib")
        self.assertEqual(storage_key(self.tmp / "data/uploads/p1/a.csv"), "uploads/p1/a.csv")

    def test_legacy_absolute_paths_translate(self):
        legacy_model = "/Users/someone/Desktop/amda_research/artifacts/models/p1/m/v2/model.joblib"
        legacy_upload = "/private/tmp/old/ui_copy/data/uploads/p1/batch.csv"
        self.assertEqual(storage_key(legacy_model), "artifacts/models/p1/m/v2/model.joblib")
        self.assertEqual(storage_key(legacy_upload), "uploads/p1/batch.csv")
        self.assertEqual(local_path_for(legacy_upload), self.tmp / "data/uploads/p1/batch.csv")

    def test_paths_outside_roots_and_traversal_are_rejected(self):
        self.assertIsNone(storage_key("/etc/passwd"))
        self.assertIsNone(storage_key("/x/data/uploads/../../etc/passwd"))
        self.assertIsNone(storage_key(""))
        self.assertEqual(local_path_for("/etc/passwd"), Path("/etc/passwd").resolve())


class TestWriteThroughAndFetch(StorageTestCase):
    def test_persist_then_restore_after_local_loss(self):
        p = self.write("data/uploads/p1/batch.csv", b"a,b\n1,2\n")
        self.assertEqual(persist(p), "uploads/p1/batch.csv")
        p.unlink()
        restored = ensure_local(p)
        self.assertEqual(restored.read_bytes(), b"a,b\n1,2\n")

    def test_legacy_path_is_fetched_to_this_server(self):
        p = self.write("data/uploads/p1/batch.csv", b"x")
        persist(p)
        p.unlink()
        restored = ensure_local("/Users/someone/elsewhere/data/uploads/p1/batch.csv")
        self.assertEqual(restored, self.tmp / "data/uploads/p1/batch.csv")
        self.assertEqual(restored.read_bytes(), b"x")

    def test_missing_everywhere_returns_nonexistent_path(self):
        self.assertFalse(ensure_local("data/uploads/p1/never.csv").exists())

    def test_upload_failure_raises(self):
        set_store(_FailingStore())
        p = self.write("data/uploads/p1/batch.csv")
        with self.assertRaises(StorageError):
            persist(p, attempts=2)

    def test_local_backend_keeps_everything_on_disk(self):
        set_store(LocalBlobStore())
        p = self.write("artifacts/models/p1/m/v1/model.joblib")
        self.assertEqual(persist(p), "artifacts/models/p1/m/v1/model.joblib")
        self.assertEqual(ensure_local(p), p)


class TestRegistryOnFreshServer(StorageTestCase):
    def _register(self, registry: ModelRegistry):
        X = np.array([[0.0, 1.0], [1.0, 0.0], [0.2, 0.9], [0.9, 0.1]])
        y = np.array([0, 1, 0, 1])
        scaler = StandardScaler().fit(X)
        model = LogisticRegression().fit(scaler.transform(X), y)
        return registry.register_model(
            model_name="incumbent_classifier", model_obj=model, preprocessor_obj=scaler,
            metrics={"macro_f1": 1.0}, feature_schema={"features": ["a", "b"]}, project_id="p1",
        )

    def test_models_and_registry_index_survive_a_wiped_disk(self):
        entry = self._register(ModelRegistry())
        self.assertIn("artifacts/models/registry_manifest.json", self.remote.objects)
        shutil.rmtree(self.tmp / "artifacts")  # a redeployed server starts with an empty disk

        fresh = ModelRegistry()
        self.assertIn(entry.model_id, {m.model_id for m in fresh.list_models()})
        self.assertIsNotNone(fresh.find_by_artifact_path(entry.artifact_path))
        model, prep = fresh.load_model_artifacts(entry.model_id, project_id="p1")
        self.assertEqual(model.predict(prep.transform([[0.0, 1.0]]))[0], 0)

    def test_tampered_remote_artifact_is_rejected(self):
        entry = self._register(ModelRegistry())
        key = storage_key(entry.artifact_path)
        self.remote.objects[key] = self.remote.objects[key] + b"tampered"
        shutil.rmtree(self.tmp / "artifacts")
        fresh = ModelRegistry()
        with self.assertRaises(UnsafeArtifactError):
            fresh.load_model_artifacts(entry.model_id, project_id="p1")

    def test_failed_upload_aborts_registration(self):
        set_store(_FailingStore())
        registry = ModelRegistry()
        with self.assertRaises(StorageError):
            self._register(registry)
        self.assertEqual(ModelRegistry().list_models(), [])

    def test_safe_load_still_refuses_files_outside_storage(self):
        outside = Path(tempfile.mkdtemp(prefix="amda_outside_")) / "model.joblib"
        outside.write_bytes(b"x")
        try:
            with self.assertRaises(UnsafeArtifactError):
                safe_load_artifact(outside)
        finally:
            shutil.rmtree(outside.parent, ignore_errors=True)


class TestRedaction(unittest.TestCase):
    def test_password_is_removed_from_tracking_uri(self):
        uri = "postgresql://postgres.ref:s3cret-pw@aws-0-x.pooler.supabase.com:5432/postgres?options=-csearch_path%3Dmlflow"
        redacted = redact_uri(uri)
        self.assertNotIn("s3cret-pw", redacted)
        self.assertIn("postgres.ref:***@aws-0-x.pooler.supabase.com", redacted)
        self.assertEqual(redact_uri("sqlite:///artifacts/mlflow.db"), "sqlite:///artifacts/mlflow.db")


if __name__ == "__main__":
    unittest.main()
