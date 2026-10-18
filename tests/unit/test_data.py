"""Unit tests for AMDA Data Ingestion, Profiling, Validation, and Preprocessing."""

import unittest
import sys
from pathlib import Path
import numpy as np
import pandas as pd

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.data import (
    load_dataset,
    compute_content_hash,
    validate_dataset_quality,
    profile_dataset,
    split_dataset,
    create_elec2_feature_pipeline,
    LeakageSafePreprocessor,
    DatasetSchema,
)


class TestDataModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Load sample from real ELEC2 dataset
        cls.data_path = Path("amda_notebook.ipynb/electricity-normalized.csv")
        if cls.data_path.exists():
            cls.df, cls.content_hash = load_dataset(cls.data_path, nrows=500)
        else:
            # Fallback synthetic data matching ELEC2 schema
            np.random.seed(42)
            cls.df = pd.DataFrame({
                "date": np.random.uniform(0, 1, 500),
                "day": np.random.randint(1, 8, 500),
                "period": np.random.uniform(0, 1, 500),
                "nswprice": np.random.uniform(0.01, 0.1, 500),
                "nswdemand": np.random.uniform(0.1, 0.9, 500),
                "vicprice": np.random.uniform(0.001, 0.05, 500),
                "vicdemand": np.random.uniform(0.1, 0.8, 500),
                "transfer": np.random.uniform(0.1, 0.9, 500),
                "class": np.random.choice(["DOWN", "UP"], 500),
            })
            cls.content_hash = "mock_hash_123"

    def test_load_dataset_and_hash(self):
        self.assertIsInstance(self.df, pd.DataFrame)
        self.assertGreater(len(self.df), 0)
        self.assertIsInstance(self.content_hash, str)
        self.assertEqual(len(self.content_hash), 64) # SHA-256 length

    def test_infer_dataset_schema(self):
        schema = DatasetSchema.infer_from_dataframe(self.df, target_column="class")
        self.assertEqual(schema.row_count, len(self.df))
        self.assertEqual(schema.target_column, "class")
        self.assertEqual(len(schema.columns), len(self.df.columns))
        self.assertNotIn("class", schema.feature_columns)

    def test_validate_dataset_quality(self):
        report = validate_dataset_quality(self.df, target_column="class")
        self.assertTrue(report.is_valid)
        self.assertEqual(len(report.issues), 0)
        self.assertIn("target_distribution", report.metrics)

    def test_profile_dataset(self):
        profile = profile_dataset(self.df, target_column="class")
        self.assertEqual(profile.row_count, len(self.df))
        self.assertIn("nswprice", profile.columns)
        nsw_profile = profile.columns["nswprice"]
        self.assertIn("mean", nsw_profile.stats)
        self.assertIn("std", nsw_profile.stats)
        self.assertIsNotNone(nsw_profile.histogram)

    def test_split_dataset(self):
        X_train, X_val, X_test, y_train, y_val, y_test, encoder = split_dataset(
            self.df,
            target_column="class",
            train_ratio=0.60,
            val_ratio=0.20,
            test_ratio=0.20,
            random_state=42,
        )
        self.assertEqual(len(X_train) + len(X_val) + len(X_test), len(self.df))
        self.assertEqual(len(y_train), len(X_train))
        self.assertEqual(len(y_val), len(X_val))
        self.assertEqual(len(y_test), len(X_test))
        # Ensure 2 classes encoded
        self.assertEqual(len(encoder.classes_), 2)

    def test_feature_engineering_pipeline(self):
        X = self.df.drop(columns=["class"])
        fe = create_elec2_feature_pipeline(X)
        self.assertIn("price_difference_nsw_vic", fe.columns)
        self.assertIn("price_ratio_nsw_vic", fe.columns)
        self.assertIn("demand_difference_nsw_vic", fe.columns)
        self.assertIn("absolute_transfer", fe.columns)
        self.assertIn("day_sin", fe.columns)
        self.assertIn("period_cos", fe.columns)

    def test_leakage_safe_preprocessor(self):
        X_train, X_val, X_test, y_train, y_val, y_test, _ = split_dataset(
            self.df, target_column="class", random_state=42
        )
        preprocessor = LeakageSafePreprocessor(k_features=10, pca_components=5, random_state=42)
        X_train_trans = preprocessor.fit_transform(X_train, y_train)
        X_val_trans = preprocessor.transform(X_val)

        self.assertEqual(X_train_trans.shape[0], len(X_train))
        self.assertEqual(X_train_trans.shape[1], 5) # 5 PCA components
        self.assertEqual(X_val_trans.shape[0], len(X_val))
        self.assertEqual(X_val_trans.shape[1], 5)


if __name__ == "__main__":
    unittest.main()
