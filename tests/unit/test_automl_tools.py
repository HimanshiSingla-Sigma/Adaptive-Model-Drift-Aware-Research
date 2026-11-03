"""Unit and regression tests for AMDA AutoML Tools and Leakage-Safe Preprocessing Pipeline."""

import unittest
import sys
import shutil
from pathlib import Path
import numpy as np
import pandas as pd

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.agents.automl_tools import (
    clean_dataset_tool,
    preprocess_features_tool,
    transform_and_split_tool,
    TabularPreprocessor,
    FoldPreprocessor,
    SEARCH_SPACES,
    build_estimator,
    tune_hyperparameters_tool,
)
from amda.agents.automl_pipeline import run_automl_multi_agent_pipeline


class TestAutoMLTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        np.random.seed(42)
        cls.n_samples = 200
        cls.df = pd.DataFrame({
            "num_feat1": np.random.normal(10, 2, cls.n_samples),
            "num_feat2": np.random.uniform(0, 100, cls.n_samples),
            "cat_feat": np.random.choice(["red", "blue", "green"], cls.n_samples),
            "constant_col": [1] * cls.n_samples,
            "target": np.random.choice(["churn", "retain"], cls.n_samples),
        })
        cls.test_artifacts_dir = Path("artifacts/test_automl_artifacts")
        cls.test_artifacts_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        if cls.test_artifacts_dir.exists():
            shutil.rmtree(cls.test_artifacts_dir, ignore_errors=True)

    def test_clean_dataset_tool(self):
        df_with_dups = self.df.copy()
        # Add duplicate row
        df_with_dups = pd.concat([df_with_dups, df_with_dups.iloc[[0]]], ignore_index=True)
        # Add NaN target row
        df_with_dups.loc[len(df_with_dups)] = [5.0, 10.0, "red", 1, np.nan]

        cleaned, log = clean_dataset_tool(
            df=df_with_dups,
            target_col="target",
            drop_duplicates=True,
            impute_in_pipeline=True,
        )
        self.assertEqual(len(cleaned), self.n_samples)
        self.assertEqual(log.details["duplicates_removed"], 1)
        self.assertEqual(log.status, "completed")

    def test_preprocess_features_tool(self):
        feature_df, y, feat_names, target_classes, log = preprocess_features_tool(
            df=self.df,
            target_col="target",
            scaling="standard",
        )
        self.assertIsInstance(feature_df, pd.DataFrame)
        self.assertEqual(len(y), self.n_samples)
        self.assertNotIn("constant_col", feat_names) # Constant feature should be dropped
        self.assertIn("num_feat1", feat_names)
        self.assertIn("cat_feat", feat_names)
        self.assertEqual(len(target_classes), 2)
        self.assertEqual(log.status, "completed")

    def test_zero_data_leakage_invariance(self):
        """Mathematical proof: Mutating test data must have zero influence on training features or baseline profile."""
        feature_df, y, feat_names, target_classes, _ = preprocess_features_tool(
            df=self.df,
            target_col="target",
        )

        # Run 1: Original dataset
        X_train_1, y_train_1, X_val_1, y_val_1, X_test_1, y_test_1, profile_1, _ = transform_and_split_tool(
            X=feature_df,
            y=y,
            feature_names=feat_names,
            test_size=0.2,
            val_size=0.1,
            seed=42,
        )

        # Create perturbed dataset where ONLY test rows are given extreme perturbations
        perturbed_df = feature_df.copy()
        # Find which indices belong to the test partition
        from sklearn.model_selection import train_test_split
        stratify = y if len(np.unique(y)) > 1 and np.min(np.bincount(y)) >= 2 else None
        _, test_indices = train_test_split(
            np.arange(len(feature_df)), test_size=0.2, random_state=42, stratify=stratify
        )
        perturbed_df.loc[test_indices, "num_feat1"] += 1000000.0  # Massive outlier in test set only

        # Run 2: Partition with perturbed test set
        X_train_2, y_train_2, X_val_2, y_val_2, X_test_2, y_test_2, profile_2, _ = transform_and_split_tool(
            X=perturbed_df,
            y=y,
            feature_names=feat_names,
            test_size=0.2,
            val_size=0.1,
            seed=42,
        )

        # 1. Training feature representations MUST be bit-for-bit identical
        np.testing.assert_allclose(X_train_1, X_train_2, atol=1e-12, err_msg="Leakage detected: X_train changed due to test perturbations!")
        # 2. Validation representations MUST also be identical
        np.testing.assert_allclose(X_val_1, X_val_2, atol=1e-12, err_msg="Leakage detected: X_val changed due to test perturbations!")
        # 3. Baseline drift statistical profiles MUST be identical
        for feat in feat_names:
            if feat in profile_1 and feat in profile_2:
                self.assertAlmostEqual(profile_1[feat]["mean"], profile_2[feat]["mean"], places=10)
                self.assertAlmostEqual(profile_1[feat]["std"], profile_2[feat]["std"], places=10)

    def test_unseen_categorical_handling(self):
        train_df = pd.DataFrame({
            "num": [1.0, 2.0, 3.0, 4.0],
            "cat": ["A", "B", "A", "B"],
        })
        test_df = pd.DataFrame({
            "num": [5.0, 6.0],
            "cat": ["UNSEEN_CATEGORY_X", "UNSEEN_CATEGORY_Y"],
        })

        prep = TabularPreprocessor(num_cols=["num"], cat_cols=["cat"], scaling="standard")
        prep.fit(train_df)
        transformed_test = prep.transform(test_df)
        self.assertEqual(transformed_test.shape, (2, 2))
        self.assertFalse(np.isnan(transformed_test).any())

    def test_preprocessor_save_load_lifecycle(self):
        train_df = pd.DataFrame({
            "num": [10.0, 20.0, 30.0, 40.0],
            "cat": ["alpha", "beta", "alpha", "beta"],
        })
        save_path = self.test_artifacts_dir / "test_pipeline.joblib"

        prep = TabularPreprocessor(num_cols=["num"], cat_cols=["cat"], scaling="standard")
        prep.fit(train_df)
        prep.save(save_path)
        self.assertTrue(save_path.exists())

        loaded_prep = TabularPreprocessor.load(save_path)
        self.assertTrue(loaded_prep.is_fitted)
        out = loaded_prep.transform(train_df)
        self.assertEqual(out.shape, (4, 2))

    def test_temporal_non_shuffled_split(self):
        n = 100
        feature_df = pd.DataFrame({"x": np.arange(n)})
        y = np.arange(n)

        X_train, y_train, X_val, y_val, X_test, y_test, _, log = transform_and_split_tool(
            X=feature_df,
            y=y,
            feature_names=["x"],
            test_size=0.2,
            val_size=0.1,
            shuffle=False,
        )
        self.assertEqual(len(y_train), 70)
        self.assertEqual(len(y_val), 10)
        self.assertEqual(len(y_test), 20)
        # Verify chronological order
        self.assertTrue(np.all(np.diff(y_train) > 0))
        self.assertEqual(y_train[-1] + 1, y_val[0])
        self.assertEqual(y_val[-1] + 1, y_test[0])

    def test_automl_pipeline_end_to_end(self):
        result = run_automl_multi_agent_pipeline(
            df=self.df,
            dataset_name="Synthetic_Test_DS",
            target_column="target",
            model_type="random_forest",
            test_size=0.2,
            seed=42,
            scaling="standard",
            missing_strategy="median",
            project_name="Pipeline_EndToEnd_Test_Project",
        )
        self.assertEqual(result["status"], "success")
        self.assertIn("accuracy", result["metrics"])
        self.assertIn("macro_f1", result["metrics"])
        # clean, preprocess, split, tune (CV), train, explain, persist
        self.assertEqual(len(result["tool_execution_logs"]), 7)
        self.assertEqual([l["tool_name"] for l in result["tool_execution_logs"]][3], "tune_hyperparameters_tool")
        self.assertTrue(result["hyperparameter_tuning"]["tuned"])
        self.assertNotIn("X_train_raw", result["tool_execution_logs"][2]["details"])   # raw rows never leave the server


class TestHyperparameterTuning(unittest.TestCase):
    """Cross-validated grid search on the training partition (leakage-safe: preprocessing refitted per fold)."""

    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(7)
        n = 240
        cls.X = pd.DataFrame({
            "a": rng.normal(0, 1, n), "b": rng.normal(5, 2, n), "c": rng.choice(["x", "y", "z"], n),
        })
        cls.X.loc[rng.random(n) < 0.05, "a"] = np.nan
        cls.y = ((cls.X["a"].fillna(0) + 0.5 * (cls.X["c"] == "x")) > 0.2).astype(int).to_numpy()
        cls.features = ["a", "b", "c"]

    def test_best_params_come_from_the_grid_and_default_is_scored(self):
        best, summary, log = tune_hyperparameters_tool(self.X, self.y, self.features, "decision_tree", seed=42, cv_folds=5)
        grid = SEARCH_SPACES["decision_tree"]
        self.assertTrue(summary["tuned"])
        self.assertEqual(summary["cv_folds"], 5)
        self.assertEqual(summary["candidates_evaluated"], len(grid["max_depth"]) * len(grid["min_samples_leaf"]))
        for k, v in best.items():
            self.assertIn(v, grid[k])
        self.assertIsNotNone(summary["default_cv_macro_f1_mean"])   # the default setting is part of every grid
        self.assertGreaterEqual(summary["best_cv_macro_f1_mean"], summary["default_cv_macro_f1_mean"])
        self.assertEqual(log.tool_name, "tune_hyperparameters_tool")

    def test_tuning_is_deterministic_for_a_seed(self):
        a = tune_hyperparameters_tool(self.X, self.y, self.features, "logistic_regression", seed=3, cv_folds=4)
        b = tune_hyperparameters_tool(self.X, self.y, self.features, "logistic_regression", seed=3, cv_folds=4)
        self.assertEqual(a[0], b[0])
        self.assertEqual(a[1]["candidates"], b[1]["candidates"])

    def test_skips_when_a_class_is_too_small_for_cv(self):
        y = np.zeros(len(self.y), dtype=int)
        y[0] = 1   # one positive row: no stratified split is possible
        best, summary, log = tune_hyperparameters_tool(self.X, y, self.features, "random_forest", cv_folds=5)
        self.assertEqual(best, {})
        self.assertFalse(summary["tuned"])
        self.assertEqual(log.status, "skipped")

    def test_fold_preprocessor_learns_only_from_the_rows_it_is_fitted_on(self):
        half = self.X.iloc[:120]
        fp = FoldPreprocessor(num_cols=["a", "b"], cat_cols=["c"]).fit(half)
        refit = TabularPreprocessor(num_cols=["a", "b"], cat_cols=["c"]).fit(half)
        np.testing.assert_allclose(fp.transform(self.X.iloc[120:]), refit.transform(self.X.iloc[120:]))
        full = TabularPreprocessor(num_cols=["a", "b"], cat_cols=["c"]).fit(self.X)
        self.assertFalse(np.allclose(fp.transform(self.X.iloc[120:]), full.transform(self.X.iloc[120:])))

    def test_build_estimator_applies_tuned_values_over_defaults(self):
        default, _ = build_estimator("random_forest", seed=1)
        tuned, _ = build_estimator("rf", seed=1, hyperparameters={"max_depth": 10, "n_estimators": 200})
        self.assertEqual((default.max_depth, default.n_estimators, default.min_samples_leaf), (None, 100, 2))
        self.assertEqual((tuned.max_depth, tuned.n_estimators, tuned.min_samples_leaf), (10, 200, 2))


if __name__ == "__main__":
    unittest.main()
