"""Unit tests for AMDA Configuration Loader and Validation."""

import unittest
import sys
from pathlib import Path

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from amda.config import (
    load_protocol,
    load_dataset_config,
    load_policy_config,
    ProtocolConfig,
    DatasetConfig,
    PolicyConfig,
)


class TestConfigLoading(unittest.TestCase):
    def test_load_protocol_v1(self):
        proto = load_protocol("protocol_v1.yaml")
        self.assertIsInstance(proto, ProtocolConfig)
        self.assertEqual(proto.version, "1.0.0")
        self.assertEqual(proto.seeds, [42, 123, 456, 789, 1024])
        self.assertEqual(proto.actions, ["RETRAIN", "UPDATE", "REUSE", "SKIP"])
        self.assertAlmostEqual(proto.severity.alpha, 0.40)
        self.assertAlmostEqual(proto.severity.beta, 0.30)
        self.assertAlmostEqual(proto.severity.gamma, 0.30)
        self.assertAlmostEqual(proto.costs.c_retrain, 1.00)
        self.assertAlmostEqual(proto.costs.c_update, 0.30)
        self.assertAlmostEqual(proto.costs.c_reuse, 0.10)
        self.assertAlmostEqual(proto.costs.c_skip, 0.00)
        self.assertAlmostEqual(proto.costs.c_stale, 0.20)
        self.assertAlmostEqual(proto.costs.lambda_tradeoff, 0.50)

    def test_load_elec2_dataset_config(self):
        ds = load_dataset_config("elec2")
        self.assertIsInstance(ds, DatasetConfig)
        self.assertEqual(ds.name, "elec2")
        self.assertEqual(ds.target_column, "class")
        self.assertEqual(ds.positive_class, "UP")
        self.assertEqual(ds.negative_class, "DOWN")
        self.assertEqual(len(ds.raw_columns), 8)
        self.assertIn("nswprice", [c["name"] for c in ds.raw_columns])

    def test_load_mimic_dataset_config(self):
        ds = load_dataset_config("mimic")
        self.assertIsInstance(ds, DatasetConfig)
        self.assertEqual(ds.name, "mimic")
        self.assertEqual(ds.target_column, "mortality")
        self.assertEqual(len(ds.raw_columns), 12)

    def test_load_default_amda_policy_config(self):
        pol = load_policy_config("default_amda")
        self.assertIsInstance(pol, PolicyConfig)
        self.assertEqual(pol.variant, "A0")
        self.assertEqual(pol.name, "AMDA_FULL")
        self.assertAlmostEqual(pol.weights["drift_severity"]["alpha_ks"], 0.40)
        self.assertAlmostEqual(pol.thresholds["drift"]["theta_1"], 0.05)
        self.assertAlmostEqual(pol.thresholds["drift"]["theta_2"], 0.10)


if __name__ == "__main__":
    unittest.main()
