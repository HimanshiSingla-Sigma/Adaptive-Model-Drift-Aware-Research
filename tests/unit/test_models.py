"""Unit tests for AMDA Supervised Model Lifecycle, Evaluation, and Registry."""

import unittest
import sys
import shutil
from pathlib import Path
import numpy as np

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.models import (
    evaluate_classification,
    evaluate_regression,
    train_baseline_models,
    ModelPredictor,
    ModelRegistry,
)
from amda.data import LeakageSafePreprocessor, split_dataset, load_dataset
from amda.integrations import MLflowTracker, DVCTracker


class TestModelsModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data_path = Path("amda_notebook.ipynb/electricity-normalized.csv")
        df, _ = load_dataset(data_path, nrows=400)
        cls.X_train_df, cls.X_val_df, cls.X_test_df, cls.y_train, cls.y_val, cls.y_test, cls.encoder = split_dataset(
            df, target_column="class", random_state=42
        )
        cls.preprocessor = LeakageSafePreprocessor(k_features=8, pca_components=4, random_state=42)
        cls.X_train = cls.preprocessor.fit_transform(cls.X_train_df, cls.y_train)
        cls.X_val = cls.preprocessor.transform(cls.X_val_df)
        cls.X_test = cls.preprocessor.transform(cls.X_test_df)

        cls.test_registry_dir = "artifacts/test_registry"

    @classmethod
    def tearDownClass(cls):
        # Cleanup test registry directory
        if Path(cls.test_registry_dir).exists():
            shutil.rmtree(cls.test_registry_dir, ignore_errors=True)
        if Path(".dvc_meta").exists():
            shutil.rmtree(".dvc_meta", ignore_errors=True)
        if Path("artifacts/mlflow_local").exists():
            shutil.rmtree("artifacts/mlflow_local", ignore_errors=True)

    def test_evaluate_classification(self):
        y_true = np.array([0, 1, 0, 1, 1, 0])
        y_pred = np.array([0, 1, 0, 0, 1, 0])
        y_proba = np.array([[0.8, 0.2], [0.1, 0.9], [0.7, 0.3], [0.6, 0.4], [0.2, 0.8], [0.9, 0.1]])

        metrics = evaluate_classification(y_true, y_pred, y_proba, primary_metric="f1")
        self.assertIn("accuracy", metrics.metrics)
        self.assertIn("f1", metrics.metrics)
        self.assertIn("macro_f1", metrics.metrics)
        self.assertIn("roc_auc", metrics.metrics)
        self.assertGreater(metrics.metrics["accuracy"], 0.70)
        self.assertIsNotNone(metrics.confusion_matrix)

    def test_train_baseline_models(self):
        results = train_baseline_models(
            self.X_train,
            self.y_train,
            self.X_val,
            self.y_val,
            seed=42,
            model_names=["Logistic Regression", "Random Forest", "SGD Classifier"],
        )
        self.assertIn("Logistic Regression", results)
        self.assertIn("Random Forest", results)
        self.assertIn("SGD Classifier", results)

        rf_res = results["Random Forest"]
        self.assertIsNotNone(rf_res.val_metrics)
        self.assertGreater(rf_res.val_metrics.primary_metric_value, 0.50)

    def test_model_predictor(self):
        results = train_baseline_models(
            self.X_train, self.y_train, self.X_val, self.y_val, seed=42, model_names=["Logistic Regression"]
        )
        lr_model = results["Logistic Regression"].model
        predictor = ModelPredictor(lr_model, preprocessor=self.preprocessor)

        # Predict on raw DataFrame
        preds, conf = predictor.predict_with_confidence(self.X_val_df)
        self.assertEqual(len(preds), len(self.X_val_df))
        self.assertIsNotNone(conf)
        self.assertEqual(len(conf), len(self.X_val_df))

    def test_model_registry(self):
        registry = ModelRegistry(base_storage_dir=self.test_registry_dir)
        results = train_baseline_models(
            self.X_train, self.y_train, self.X_val, self.y_val, seed=42, model_names=["SGD Classifier"]
        )
        sgd = results["SGD Classifier"].model

        reg_model = registry.register_model(
            model_name="SGD_Benchmark",
            model_obj=sgd,
            preprocessor_obj=self.preprocessor,
            metrics={"val_f1": 0.72},
            feature_schema={"input_features": 8, "pca_components": 4},
            status="candidate",
        )
        self.assertEqual(reg_model.version_number, 1)
        self.assertEqual(reg_model.status, "candidate")

        # Promote to active
        promoted = registry.promote_to_active(reg_model.model_id)
        self.assertEqual(promoted.status, "active")

        active = registry.get_active_model("SGD_Benchmark")
        self.assertIsNotNone(active)
        self.assertEqual(active.model_id, reg_model.model_id)

        # Load back artifacts
        loaded_model, loaded_prep = registry.load_model_artifacts(reg_model.model_id)
        self.assertIsNotNone(loaded_model)
        self.assertIsNotNone(loaded_prep)

    def test_mlflow_and_dvc_trackers(self):
        mlflow_tracker = MLflowTracker(experiment_name="AMDA_Test")

        # 1. Test modern log_and_register_model method
        from sklearn.dummy import DummyClassifier
        dummy_model = DummyClassifier(strategy="most_frequent")
        dummy_model.fit(np.zeros((6, 2)), np.zeros(6))
        reg_result = mlflow_tracker.log_and_register_model(
            model_obj=dummy_model,
            model_name="test_classifier",
            params={"model": "DummyClassifier", "strategy": "most_frequent"},
            metrics={"f1": 0.78, "accuracy": 0.81},
            is_champion=True,
        )
        self.assertIsNotNone(reg_result)
        self.assertIn("run_id", reg_result)
        self.assertEqual(reg_result["model_name"], "test_classifier")
        self.assertTrue(reg_result["is_champion"])
        self.assertEqual(reg_result["metrics"]["accuracy"], 0.81)

        # 2. Test backwards-compatible log_run and get_run methods
        run_id = mlflow_tracker.log_run(
            run_name="test_run",
            params={"model": "RandomForest", "n_estimators": 100},
            metrics={"f1": 0.78, "accuracy": 0.81},
        )
        self.assertIsNotNone(run_id)
        retrieved_run = mlflow_tracker.get_run(run_id)
        self.assertIsNotNone(retrieved_run)
        self.assertEqual(retrieved_run["metrics"]["accuracy"], 0.81)

        dvc_tracker = DVCTracker(dvc_dir="artifacts/test_dvc")
        test_file = Path("protocol_v1.yaml")
        meta = dvc_tracker.track_file(str(test_file), stage_name="protocol")
        self.assertIn("sha256", meta)
        shutil.rmtree("artifacts/test_dvc", ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
