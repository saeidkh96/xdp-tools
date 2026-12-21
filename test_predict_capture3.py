"""Offline CSV tests using only synthetic rows and locally fitted artifacts."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_selection import SelectKBest, f_classif
from sklearn.preprocessing import MinMaxScaler
from sklearn.tree import DecisionTreeClassifier

SCRIPT = Path(__file__).with_name("predict_capture3.py").resolve()


class PredictionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.outputs = self.root / "artifacts"
        self.outputs.mkdir()
        training = pd.DataFrame(
            {"duration": [1, 2, 8, 9], "length": [4, 5, 6, 8], "noise": [3, 5, 5, 3]}
        )
        labels = [0, 0, 1, 1]
        selector = SelectKBest(f_classif, k=2).fit(training, labels)
        selected = training.loc[:, selector.get_support()]
        scaler = MinMaxScaler().fit(selected)
        model = DecisionTreeClassifier(random_state=7).fit(
            scaler.transform(selected), labels
        )
        for name, obj in [("scaler", scaler), ("selector", selector), ("gb", model)]:
            joblib.dump(obj, self.outputs / f"ddos_full_{name}_20.joblib")
        self.source = self.root / "custom flows.csv"
        self.destination = self.root / "reports" / "custom output.csv"
        training[["length", "duration"]].assign(extra=100).to_csv(
            self.source, index=False
        )

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args, "--model-dir", str(self.outputs)],
            cwd=self.root,
            text=True,
            capture_output=True,
            check=False,
            timeout=30,
        )

    def test_custom_paths_and_reordered_columns(self):
        original = self.source.read_bytes()
        result = self.cli(str(self.source), str(self.destination))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.source.read_bytes(), original)
        result = pd.read_csv(self.destination)
        self.assertEqual(result["Prediction"].tolist(), [0, 0, 1, 1])
        self.assertEqual(result["extra"].tolist(), [100] * 4)

    def test_default_input_and_output(self):
        self.source.rename(self.root / "capture3_flows.csv")
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / "capture3_flows_with_pred.csv").is_file())

    def test_missing_feature_is_reported_before_writing(self):
        self.source.write_text("length,noise\n1,2\n", encoding="utf-8")
        result = self.cli(str(self.source), str(self.destination))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("duration", result.stderr)
        self.assertFalse(self.destination.exists())

    def test_refuses_to_replace_input(self):
        original = self.source.read_bytes()
        result = self.cli(str(self.source), str(self.source))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("different", result.stderr)
        self.assertEqual(self.source.read_bytes(), original)

    def test_named_selector_recovers_training_order_for_unnamed_scaler(self):
        from predict_capture3 import selected_features

        data = pd.DataFrame({"first": [1, 2, 7, 8], "second": [3, 5, 5, 3]})
        selector = SelectKBest(f_classif, k=1).fit(data, [0, 0, 1, 1])
        scaler = MinMaxScaler().fit(selector.transform(data))
        frame = pd.DataFrame({"second": [7], " first ": [5]})
        np.testing.assert_array_equal(selected_features(frame, scaler, selector), [[5]])
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            selected_features(frame.assign(first=3), scaler, selector)

    def test_legacy_selector_checks_width_and_cleans_nonfinite_values(self):
        from predict_capture3 import selected_features

        data = np.array([[1, 3], [2, 5], [7, 5], [8, 3]])
        selector = SelectKBest(f_classif, k=1).fit(data, [0, 0, 1, 1])
        scaler = MinMaxScaler().fit(selector.transform(data))
        frame = pd.DataFrame({"first": [np.inf, np.nan, 3], "second": [3, 2, 1]})
        selected = selected_features(frame, scaler, selector)
        np.testing.assert_array_equal(np.asarray(selected).ravel(), [0, 0, 3])
        with self.assertRaisesRegex(ValueError, "2 numeric"):
            selected_features(frame.assign(unexpected=1), scaler, selector)


if __name__ == "__main__":
    unittest.main()
